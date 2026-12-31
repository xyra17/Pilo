"""Opt-in, owner-only iLink inbox. Credentials, cursors and inbound items never enter SQLite."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import re
import secrets
import time
from collections import OrderedDict
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import Field, SecretStr

from . import documents, models
from .persona import prompt
from .store import Settings, Strict, check, stamp, uid

BASE = "https://ilinkai.weixin.qq.com"
CDN = "https://novac2c.cdn.weixin.qq.com/c2c/download"
CHANNEL = "3.0.0/pilo-2.3.0"
COMMON = {"iLink-App-Id": "bot", "iLink-App-ClientVersion": str(3 << 16)}
MAX_BODY = 3 * 1024**2
TTL = 1800


class Pin(Strict):
    code: SecretStr | None = None


class Reply(Strict):
    ref: str = Field(pattern="^[a-f0-9]{32}$")
    text: str = Field(min_length=1, max_length=2000)


def trusted(value, cdn=False):
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        allowed = (
            host == "novac2c.cdn.weixin.qq.com"
            if cdn
            else host.endswith(".weixin.qq.com") and re.fullmatch(r"[a-z0-9.-]+", host)
        )
        return bool(
            allowed
            and not url.username
            and not url.password
            and url.port in (None, 443)
            and url.scheme == "https"
            and not url.fragment
            and not re.search(r"[\s\\\x00-\x1f]", value)
            and (cdn or (url.path in ("", "/") and not url.query))
        )
    except ValueError:
        return False


def parse_file(blob, media, hexkey=None, image=False):
    """Read a received attachment with the sender-provided key using the iLink media format."""
    try:
        if hexkey:
            key = bytes.fromhex(hexkey)
        elif media.get("aes_key"):
            key = base64.b64decode(media["aes_key"], validate=True)
            if len(key) == 32:
                key = bytes.fromhex(key.decode("ascii"))
        elif image:
            return blob
        else:
            raise ValueError
        if len(key) != 16 or len(blob) % 16:
            raise ValueError
        stream = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
        data = stream.update(blob) + stream.finalize()
        unpad = padding.PKCS7(128).unpadder()
        return unpad.update(data) + unpad.finalize()
    except (TypeError, ValueError, UnicodeError):
        raise HTTPException(422, "附件未能正常读取。请在微信里重新选择这份文件。") from None


class Inbox:
    def __init__(self, store, transport=None):
        self.store = store
        self.transport = transport
        self.lock = asyncio.Lock()
        self.reader = None
        self.reset()

    def reset(self):
        self.state = "off"
        self.anchor = uid()
        self.link = self.code = self.token = self.owner = self.bot = ""
        self.cursor = self.notice = ""
        self.deadline = 0
        self.host = BASE
        self.items = OrderedDict()
        self.recent = OrderedDict()

    def enabled(self):
        check(self.store.settings().allow_tools, "工具已关闭", 403)

    async def close(self):
        task = self.reader
        self.reader = None
        self.reset()
        if task and task is not asyncio.current_task():
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def request(self, path, *, payload=None, params=None, auth=False, host=None):
        self.enabled()
        server = host or self.host
        check(trusted(server), "微信服务地址不可用", 502)
        headers = dict(COMMON)
        if payload is not None:
            headers.update(
                {
                    "AuthorizationType": "ilink_bot_token",
                    "X-WECHAT-UIN": base64.b64encode(str(secrets.randbits(32)).encode()).decode(),
                }
            )
        if auth:
            check(self.token, "请先连接微信", 409)
            headers["Authorization"] = "Bearer " + self.token
            payload = {
                **(payload or {}),
                "base_info": {"channel_version": CHANNEL, "bot_agent": "Pilo/2.0"},
            }
        try:
            async with httpx.AsyncClient(
                transport=self.transport,
                trust_env=False,
                follow_redirects=False,
                timeout=httpx.Timeout(39, connect=7),
            ) as http:
                url = server.rstrip("/") + "/ilink/bot/" + path
                async with http.stream(
                    "GET" if payload is None else "POST", url, headers=headers, json=payload, params=params
                ) as res:
                    res.raise_for_status()
                    body = bytearray()
                    async for piece in res.aiter_bytes():
                        check(len(body) + len(piece) <= MAX_BODY, "微信返回内容太大，请重新连接", 502)
                        body.extend(piece)
                data = json.loads(body)
                if not isinstance(data, dict):
                    raise TypeError
                if -14 in (data.get("errcode"), data.get("ret")):
                    raise HTTPException(401, "微信连接已失效，请重新扫码。")
                check(
                    not (data.get("ret") or data.get("errcode")),
                    "微信服务未接受此请求。请在微信里核对连接。",
                    422,
                )
                return data
        except httpx.TimeoutException:
            if path in ("getupdates", "get_qrcode_status"):
                return {}
            raise HTTPException(504, "等待微信回执超时，请先检查微信。") from None
        except (httpx.HTTPError, ValueError, TypeError):
            raise HTTPException(502, "未收到完整的微信回执，请检查网络和微信状态。") from None

    def status(self):
        if self.state in ("wait", "scanned", "pin") and self.deadline < time.monotonic():
            self.reset()
            self.state = "expired"
        for k in list(self.items):
            if self.items[k]["until"] < time.monotonic():
                del self.items[k]
        return {
            "state": self.state,
            "detail": self.notice,
            "peer": ("扫码者 · " + self.owner[-6:]) if self.owner else "",
            "messages": [
                {k: item[k] for k in ("id", "text", "received", "file", "can_reply", "sent")}
                for item in reversed(self.items.values())
            ],
        }

    def qr(self):
        from qrcode import make

        check(self.status()["state"] in ("wait", "scanned", "pin") and self.link, "二维码已失效", 409)
        out = io.BytesIO()
        make(self.link, box_size=6, border=4).save(out, format="PNG")
        return out.getvalue()

    async def start(self):
        async with self.lock:
            self.enabled()
            check(self.state != "connected", "请先断开现有微信连接", 409)
            await self.close()
            key = self.anchor
            qr = await self.request(
                "get_bot_qrcode", payload={"local_token_list": []}, params={"bot_type": 3}, host=BASE
            )
            check(key == self.anchor, "这次登录已经取消", 409)
            link = qr.get("qrcode_img_content")
            code = qr.get("qrcode")
            check(
                isinstance(link, str)
                and 0 < len(link) < 2000
                and isinstance(code, str)
                and 0 < len(code) < 3000,
                "微信没有返回有效的登录二维码。",
                502,
            )
            self.link = link
            self.code = code
            self.state = "wait"
            self.deadline = time.monotonic() + 180
            return self.status()

    async def poll(self, pin=None):
        async with self.lock:
            key = self.anchor
            state = self.status()["state"]
            check(state in ("wait", "scanned", "pin"), "请先生成新的微信二维码", 409)
            params = {"qrcode": self.code}
            if state == "pin":
                check(pin and re.fullmatch(r"[0-9]{4,10}", pin), "请输入微信提供的数字验证码", 422)
                params["verify_code"] = pin
            data = await self.request("get_qrcode_status", params=params)
            check(key == self.anchor, "这次连接已结束", 409)
            status = str(data.get("status", "wait"))
            if status == "confirmed":
                host = data.get("baseurl") or BASE
                check(trusted(host), "微信返回的地址不受支持", 502)
                check(
                    all(
                        isinstance(data.get(k), str) and data[k]
                        for k in ("bot_token", "ilink_user_id", "ilink_bot_id")
                    ),
                    "缺少用户标识，不能确认是你本人，已停止连接。",
                    409,
                )
                self.host = host.rstrip("/")
                self.token = data["bot_token"]
                self.owner = data["ilink_user_id"]
                self.bot = data["ilink_bot_id"]
                self.code = self.link = ""
                self.state = "connected"
                self.reader = asyncio.create_task(self.listen(key))
            elif status == "scaned_but_redirect":
                host = str(data.get("redirect_host", ""))
                if not host.startswith("https://"):
                    host = "https://" + host
                check(trusted(host), "请求跳转到不受支持的地址", 502)
                self.host = host.rstrip("/")
                self.state = "scanned"
            elif "need_verifycode" in status:
                self.state = "pin"
            elif status in ("scaned", "scanned"):
                self.state = "scanned"
            elif status not in ("wait", ""):
                self.reset()
                self.state = "expired"
                self.notice = "二维码过期或绑定未完成。请在微信里核对后重试。"
            return self.status()

    def receive(self, data):
        if data.get("get_updates_buf") and isinstance(data["get_updates_buf"], str):
            self.cursor = data["get_updates_buf"]
        for msg in (data.get("msgs") or [])[:150]:
            if (
                not isinstance(msg, dict)
                or not self.owner
                or msg.get("from_user_id") != self.owner
                or msg.get("message_type") != 1
            ):
                continue
            if (
                msg.get("group_id")
                or msg.get("room_id")
                or msg.get("to_user_id") not in (None, "", self.bot)
            ):
                continue
            if msg.get("message_state") not in (None, 2):
                continue
            identifier = str(msg.get("message_id") or msg.get("client_id") or msg.get("seq") or "")
            if not identifier or identifier in self.recent:
                continue
            parts = []
            file = None
            private = None
            for item in (msg.get("item_list") or [])[:32]:
                if not isinstance(item, dict):
                    continue
                if item.get("type") in (1, 3):
                    block = item.get("text_item") if item.get("type") == 1 else item.get("voice_item")
                    if isinstance(block, dict) and isinstance(block.get("text"), str):
                        parts.append(block["text"])
                elif item.get("type") in (2, 4) and not private:
                    pic = item["type"] == 2
                    block = item.get("image_item" if pic else "file_item")
                    if not isinstance(block, dict) or not isinstance(block.get("media"), dict):
                        continue
                    name = (
                        "微信图片.jpg" if pic else Path(str(block.get("file_name", "微信文件"))).name[:160]
                    )
                    file = {"name": name, "image": pic}
                    private = {"media": block["media"], "hexkey": block.get("aeskey") if pic else None}
            text = "\n".join(parts).strip()[:12000]
            if not text and not private:
                continue
            self.recent[identifier] = True
            key = uid()
            context = msg.get("context_token") or ""
            self.items[key] = {
                "id": key,
                "context": context,
                "text": text,
                "file": file,
                "media": private,
                "received": stamp(),
                "can_reply": bool(context),
                "sent": False,
                "until": time.monotonic() + TTL,
            }
            while len(self.items) > 40:
                self.items.popitem(last=False)
            while len(self.recent) > 400:
                self.recent.popitem(last=False)

    async def listen(self, session):
        failures = 0
        while self.anchor == session and self.state == "connected":
            try:
                data = await self.request("getupdates", payload={"get_updates_buf": self.cursor}, auth=True)
                if self.anchor != session:
                    return
                self.receive(data)
                failures = 0
                self.notice = ""
                self.status()
                await asyncio.sleep(0.55)
            except (HTTPException, KeyError, TypeError, ValueError, AttributeError) as exc:
                if self.anchor != session:
                    return
                if isinstance(exc, HTTPException) and exc.status_code in (401, 403):
                    self.reset()
                    self.state = "expired"
                    self.notice = "连接已结束。请核对微信授权后重新连接。"
                    return
                failures += 1
                self.notice = "这次没有收到消息，稍后会自动重连。"
                await asyncio.sleep(min(2 ** min(6, failures), 60))

    def item(self, ref):
        self.enabled()
        self.status()
        check(self.state == "connected" and ref in self.items, "微信连接或消息已过期", 409)
        return self.items[ref]

    def prepare(self, values):
        reply = Reply.model_validate(values)
        msg = self.item(reply.ref)
        check(msg["can_reply"] and not msg["sent"], "此消息已回复或不能继续回复", 409)
        return {"ref": reply.ref, "text": reply.text, "peer": self.status()["peer"], "session": self.anchor}

    async def send(self, payload, key):
        check(payload["session"] == self.anchor, "微信连接已改变，请重新预览", 409)
        msg = self.item(payload["ref"])
        check(msg["can_reply"] and not msg["sent"], "这条消息已经处理，请核对微信。", 409)
        # Reserve once before network I/O. No retry even after an ambiguous receipt.
        msg["can_reply"] = False
        response = await self.request(
            "sendmessage",
            auth=True,
            payload={
                "msg": {
                    "from_user_id": "",
                    "to_user_id": self.owner,
                    "client_id": "pilo-" + key,
                    "message_type": 2,
                    "message_state": 2,
                    "context_token": msg["context"],
                    "item_list": [{"type": 1, "text_item": {"text": payload["text"]}}],
                }
            },
        )
        check(response.get("ret") == 0, "微信没有给出明确回执，请核对微信，避免重复发送。", 502)
        msg["sent"] = True
        return {"summary": "微信服务已接受回复。送达状态请在微信中核对。", "undo": False}

    async def attachment(self, ref):
        item = self.item(ref)
        check(item["file"], "没有需要读取的附件", 404)
        private = item["media"]
        media = private["media"]
        url = media.get("full_url")
        params = {}
        if url:
            check(isinstance(url, str) and trusted(url, True), "附件地址不在受支持的微信 CDN 中", 403)
        else:
            value = media.get("encrypt_query_param")
            check(isinstance(value, str) and 0 < len(value) < 4000, "附件地址不可用", 422)
            url = CDN
            params = {"encrypted_query_param": value}
        try:
            async with (
                httpx.AsyncClient(
                    transport=self.transport, trust_env=False, timeout=30, follow_redirects=False
                ) as http,
                http.stream("GET", url, params=params or None) as res,
            ):
                res.raise_for_status()
                data = bytearray()
                async for block in res.aiter_bytes():
                    check(len(data) + len(block) <= documents.UPLOAD_LIMIT + 16, "微信附件超过 15 MB", 413)
                    data.extend(block)
            blob = parse_file(bytes(data), media, private.get("hexkey"), item["file"]["image"])
            self.item(ref)
            return await asyncio.to_thread(documents.extract, item["file"]["name"], blob)
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(422, "附件已过期或无法解析，请在微信中核对。") from None


def routes(inbox):
    api = APIRouter(prefix="/api/weixin")

    @api.get("")
    async def status():
        return inbox.status()

    @api.post("/start")
    async def connect():
        return await inbox.start()

    @api.get("/qr")
    async def qr():
        return Response(inbox.qr(), media_type="image/png")

    @api.post("/poll")
    async def poll(body: Pin):
        return await inbox.poll(body.code.get_secret_value() if body.code else None)

    @api.post("/close")
    async def close():
        await inbox.close()
        return inbox.status()

    @api.delete("/items/{ref}")
    async def forget(ref: str):
        check(inbox.items.pop(ref, None))
        return inbox.status()

    @api.post("/items/{ref}/file")
    async def file(ref: str):
        return await inbox.attachment(ref)

    @api.post("/items/{ref}/draft")
    async def draft(ref: str):
        item = inbox.item(ref)
        check(item["text"], "请先选择一条文字消息", 422)
        cfg = inbox.store.settings()
        local = cfg.model if cfg.model and not cfg.model.startswith("cloud:") else models.DEFAULT
        neutral = Settings(max_tokens=560, tone=cfg.tone, personalization=False)
        system = prompt(neutral, "自动", "平静", [], private=True)
        system += "\n针对对方在微信发来的文字写一句到两段简短回复。只输出草稿。没有任何工具或用户资料，不声称已执行操作。"
        try:
            stats = models.Stats()
            value = "".join(
                [
                    s
                    async for s in models.completion(
                        [
                            {"role": "system", "content": system},
                            {"role": "user", "content": item["text"][:7000]},
                        ],
                        local,
                        neutral,
                        stats,
                    )
                ]
            )
            inbox.item(ref)
            inbox.store.usage(local, stats.input, stats.output)
            return {"text": value.strip()[:2000]}
        except (httpx.HTTPError, KeyError, ValueError):
            raise HTTPException(503, "本机模型暂时无法生成草稿。") from None

    return api
