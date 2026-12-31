"""Opt-in HTTPS companion. A second listener serves a restricted API, never the Mac administration API."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import io
import ipaddress
import secrets
import socket
import tempfile
import time
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import uvicorn
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from . import chat
from .store import Strict, check, now, stamp, uid

COOKIE = "__Host-pilo_device"
PAIR_SECONDS = 180
CONNECTION_SECONDS = 7 * 86400


@dataclass(frozen=True)
class Deadline:
    """Wall time includes Mac sleep. Monotonic time protects against a clock set backwards."""

    wall: float
    monotonic: float

    @classmethod
    def after(cls, seconds):
        return cls(time.time() + seconds, time.monotonic() + seconds)

    def remaining(self):
        return max(0, min(self.wall - time.time(), self.monotonic - time.monotonic()))


def lan_address():
    # Use the active network interface without sending a probe to an external service.
    import subprocess

    for name in ("en0", "en1", "en2", "en3", "en4", "en5", "bridge0"):
        try:
            probe = subprocess.run(
                ["/usr/sbin/ipconfig", "getifaddr", name],
                capture_output=True,
                check=False,
                text=True,
                timeout=2,
            )
            value = probe.stdout.strip()
            if value and private_address(value):
                return value
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    return None


def private_address(value):
    ip = ipaddress.ip_address(value)
    return any(
        ip in ipaddress.ip_network(block) for block in ("192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8")
    )


def certificate(folder, host):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Pilo local companion")])
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now() - timedelta(minutes=10))
        .not_valid_after(now() + timedelta(days=8))
        .add_extension(
            x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(host))]), critical=False
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    private = folder / "key.pem"
    public = folder / "cert.pem"
    private.write_bytes(
        key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    private.chmod(0o600)
    public.write_bytes(cert.public_bytes(pem))
    return private, public, cert.fingerprint(hashes.SHA256()).hex(":", 1).upper()


def fingerprint(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Claim(Strict):
    key: str = Field(min_length=24, max_length=128)
    name: str = Field(min_length=1, max_length=48)


class Admit(Strict):
    thread: str = Field("", pattern=r"^(?:[a-f0-9]{32})?$")


class CompanionServer(uvicorn.Server):
    def __init__(self, config):
        super().__init__(config)
        self.deadline = Deadline.after(CONNECTION_SECONDS)

    async def on_tick(self, counter):
        # Uvicorn runs this even with no clients and no open settings panel.
        return not self.deadline.remaining() or await super().on_tick(counter)

    async def serve(self, sockets=None):
        # The containing Mac service owns signal handlers and shutdown.
        await self._serve(sockets=sockets)


class Devices:
    def __init__(self, app, store, dist):
        self.mac = app
        self.store = store
        self.dist = dist
        self.server = None
        self.worker = None
        self.origin = None
        self.folder = None
        self.fingerprint = ""
        self.sessions = {}
        self.link = None
        self.guard = asyncio.Lock()

    def active(self):
        return bool(
            self.server
            and self.server.started
            and not self.server.should_exit
            and self.server.deadline.remaining()
            and not self.worker.done()
        )

    def expire(self):
        if not self.active():
            self.sessions.clear()
            self.link = None
            return
        for key in list(self.sessions):
            if not self.sessions[key]["expiry"].remaining():
                del self.sessions[key]
        if self.link and not self.link[1].remaining():
            self.link = None

    def inventory(self):
        self.expire()
        active = self.active()
        return {
            "active": active,
            "origin": self.origin if active else None,
            "fingerprint": self.fingerprint if active else "",
            "qr": bool(self.link),
            "remaining": int(min(self.link[1].remaining(), self.server.deadline.remaining()))
            if self.link
            else 0,
            "sessions": [
                {k: s[k] for k in ("id", "name", "code", "approved", "created", "seen")}
                for s in self.sessions.values()
            ],
        }

    def issue(self):
        self.link = (secrets.token_urlsafe(32), Deadline.after(PAIR_SECONDS))
        return self.inventory()

    def image(self):
        import qrcode

        self.expire()
        check(self.origin and self.link, "配对码已失效", 409)
        value = self.origin + "/#pair=" + self.link[0]
        out = io.BytesIO()
        qrcode.make(value, box_size=7, border=3).save(out, format="PNG")
        return out.getvalue()

    async def start(self, host=None):
        async with self.guard:
            if self.active():
                return self.issue()
            await self._stop_locked()
            selected = host or await asyncio.to_thread(lan_address)
            check(
                selected and (private_address(selected) or selected == "127.0.0.1"),
                "没有找到可用的局域网，请先连接可信的 Wi-Fi",
                409,
            )
            folder = tempfile.TemporaryDirectory(prefix="pilo-pair-")
            sock = socket.socket()
            try:
                private, public, self.fingerprint = certificate(Path(folder.name), selected)
                sock.bind((selected, 0))
                sock.set_inheritable(False)
                self.origin = f"https://{selected}:{sock.getsockname()[1]}"
                app = self.phone_app()
                config = uvicorn.Config(
                    app,
                    host=selected,
                    port=0,
                    ssl_keyfile=str(private),
                    ssl_certfile=str(public),
                    lifespan="off",
                    access_log=False,
                    log_config=None,
                    proxy_headers=False,
                    timeout_keep_alive=5,
                    limit_concurrency=12,
                    timeout_graceful_shutdown=4,
                )
                self.server = server = CompanionServer(config)
                self.folder = folder
                self.worker = worker = asyncio.create_task(self._serve(server, sock, folder))
                for _ in range(120):
                    if self.active():
                        return self.issue()
                    if worker.done():
                        await worker
                        break
                    await asyncio.sleep(0.025)
                raise RuntimeError("listener failed")
            except (OSError, ValueError, RuntimeError, asyncio.CancelledError) as exc:
                await self._stop_locked()
                sock.close()
                folder.cleanup()
                self.origin = None
                self.fingerprint = ""
                if isinstance(exc, asyncio.CancelledError):
                    raise
                raise HTTPException(503, "无法开启手机连接，请检查网络和系统权限") from None

    async def _serve(self, server, sock, folder):
        try:
            await server.serve(sockets=[sock])
        finally:
            sock.close()
            if self.server is server:
                self.sessions.clear()
                self.link = self.server = self.worker = self.origin = self.folder = None
                self.fingerprint = ""
            folder.cleanup()

    async def _stop_locked(self):
        self.sessions.clear()
        self.link = None
        if self.server:
            self.server.should_exit = True
            await asyncio.gather(self.worker, return_exceptions=True)

    async def stop(self):
        async with self.guard:
            await self._stop_locked()

    def client(self, request, require=True):
        self.expire()
        token = request.cookies.get(COOKIE, "")
        current = self.sessions.get(fingerprint(token))
        check(current and (not require or current["approved"]), "此设备还没有获得授权，或授权已结束。", 401)
        current["seen"] = stamp()
        return current

    def phone_app(self):
        phone = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

        @phone.middleware("http")
        async def limits(req: Request, call_next):
            if not self.active() or self.mac.state.restoring:
                return JSONResponse({"detail": "这次连接已结束，请在 Mac 上重新配对。"}, status_code=403)
            origin = req.headers.get("origin")
            if (
                "https://" + req.headers.get("host", "") != self.origin
                or (origin and origin != self.origin)
                or (req.method != "GET" and req.headers.get("x-pilo") != "1")
                or req.headers.get("sec-fetch-site") == "cross-site"
                and req.url.path.startswith("/api")
                or req.headers.get("transfer-encoding")
                or not req.headers.get("content-length", "0").isdigit()
                or int(req.headers.get("content-length", "0")) > 900000
            ):
                return JSONResponse({"detail": "该请求不在配对范围内"}, status_code=403)
            res = await call_next(req)
            res.headers["Cache-Control"] = "no-store"
            res.headers["Referrer-Policy"] = "no-referrer"
            res.headers["X-Content-Type-Options"] = "nosniff"
            res.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
            )
            return res

        @phone.post("/api/phone/claim")
        async def pair(body: Claim, res: Response):
            self.expire()
            check(
                self.link and hmac.compare_digest(self.link[0], body.key),
                "配对码已使用或已过期，请在 Mac 上重新生成。",
                401,
            )
            check(len(self.sessions) < 8, "已连接的设备过多，请先在 Mac 上移除旧设备。", 409)
            self.link = None
            secret = secrets.token_urlsafe(40)
            device = {
                "name": body.name,
                "id": uid(),
                "approved": False,
                "created": stamp(),
                "seen": stamp(),
                "code": str(secrets.randbelow(1000000)).zfill(6),
                "expiry": Deadline.after(PAIR_SECONDS),
                "allowed": set(),
            }
            self.sessions[fingerprint(secret)] = device
            res.set_cookie(
                COOKIE,
                secret,
                max_age=max(1, int(self.server.deadline.remaining())),
                secure=True,
                httponly=True,
                samesite="strict",
                path="/",
            )
            return {"code": device["code"]}

        @phone.get("/api/phone/status")
        async def status(request: Request):
            s = self.client(request, False)
            return {
                "name": s["name"],
                "approved": s["approved"],
                "code": s["code"],
                "avatar": self.store.settings().portrait() if s["approved"] else "ink",
            }

        @phone.post("/api/phone/logout")
        async def logout(request: Request, res: Response):
            self.sessions.pop(fingerprint(request.cookies.get(COOKIE, "")), None)
            res.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
            return {"ok": True}

        @phone.get("/api/phone/threads")
        async def threads(request: Request):
            s = self.client(request)
            return [
                {k: r[k] for k in ("id", "title", "updated")}
                for r in self.store.threads()
                if r["id"] in s["allowed"]
            ]

        @phone.get("/api/phone/threads/{key}")
        async def thread(key: str, request: Request):
            s = self.client(request)
            check(key in s["allowed"])
            check(self.store.row("SELECT id FROM threads WHERE id=?", key))
            return [
                {k: t[k] for k in ("id", "question", "answer", "created")} for t in self.store.turns(key)
            ]

        @phone.post("/api/phone/stream")
        async def message(body: chat.Message, request: Request):
            s = self.client(request)
            check(
                not body.files and not body.replace and not body.share and not body.model,
                "此设备仅支持本机文字对话",
                403,
            )
            check(not body.thread or body.thread in s["allowed"], "未共享该对话", 403)
            request.state.companion = True
            request.state.permitted = lambda: (
                self.sessions.get(fingerprint(request.cookies.get(COOKIE, ""))) is s
                and self.active()
                and not self.mac.state.restoring
                and s["expiry"].remaining() > 0
            )
            request.state.register = lambda thread: s["allowed"].add(thread)
            return await self.mac.state.respond(body, request)

        @phone.get("/")
        async def home():
            return FileResponse(self.dist / "index.html")

        phone.mount("/", StaticFiles(directory=self.dist, check_dir=False))
        return phone


def routes(devices):
    api = APIRouter(prefix="/api/devices")

    @api.get("")
    async def inventory():
        return devices.inventory()

    @api.post("/start")
    async def start():
        return await devices.start()

    @api.post("/stop")
    async def stop():
        await devices.stop()
        return devices.inventory()

    @api.get("/qr")
    async def qr():
        return Response(devices.image(), media_type="image/png")

    @api.post("/{key}/admit")
    async def admit(key: str, body: Admit):
        devices.expire()
        session = next((v for v in devices.sessions.values() if v["id"] == key), None)
        check(session and not session["approved"], "配对请求已失效", 409)
        if body.thread:
            check(devices.store.row("SELECT id FROM threads WHERE id=?", body.thread))
            session["allowed"].add(body.thread)
        session["approved"] = True
        session["expiry"] = devices.server.deadline
        return devices.inventory()

    @api.delete("/{key}")
    async def revoke(key: str):
        digest = next((k for k, v in devices.sessions.items() if v["id"] == key), None)
        check(digest)
        devices.sessions.pop(digest)
        return devices.inventory()

    return api
