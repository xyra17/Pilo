"""Pilo's single-user Mac service and browser UI."""

from __future__ import annotations

import asyncio
import re
from contextlib import asynccontextmanager, suppress
from html import escape
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field

from . import (
    actions,
    backup,
    chat,
    desktop,
    devices,
    documents,
    growth,
    mac,
    models,
    plan,
    today,
    weixin,
)
from .memory import NEVER, PUBLIC, Memo, Memory, propose
from .models import answer as generate
from .persona import IDENTITY, RULES, mood, prompt
from .persona.language import cues
from .store import Settings, Store, Strict, check, data_path, now, stamp

HERE = Path(__file__).resolve().parent
DIST = HERE.parent / "web" / "dist"


class Turn(Strict):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class Chat(Strict):
    message: str = Field(min_length=1, max_length=4000)
    history: list[Turn] = Field(default_factory=list, max_length=8)


async def maintain(store):
    last = None
    silence = False
    check_at = 0
    while True:
        try:
            cfg = store.settings()
            if cfg.calendar_link and cfg.meeting_quiet and cfg.allow_tools:
                if asyncio.get_running_loop().time() >= check_at:
                    silence = await mac.busy(store, now())
                    check_at = asyncio.get_running_loop().time() + 55
            else:
                silence = False
                check_at = 0
            await asyncio.to_thread(today.tick, store, meeting=silence)
            here = now().astimezone(today.TZ)
            if last != here.date() and store.settings().learning:
                await asyncio.to_thread(growth.maintain_reviews, store, here.date())
                last = here.date()
        except Exception:
            import logging

            logging.getLogger("pilo").exception("维护任务暂时失败，稍后重试")
        await asyncio.sleep(15)


def create_app(path=None):
    store = Store(path or data_path())
    memory = Memory(store)

    @asynccontextmanager
    async def lifespan(app):
        worker = asyncio.create_task(maintain(store))
        try:
            yield
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker
            for cleanup in app.state.cleanup:
                await cleanup()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.store = store
    app.state.cleanup = []
    app.state.active_threads = set()
    app.state.restoring = False

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if app.state.restoring and request.url.path.startswith("/api"):
            return JSONResponse({"detail": "正在恢复备份，请稍后再试"}, status_code=503)
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if (
            not re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::\d{1,5})?", host)
            or (origin and origin != "http://" + host)
            or (request.method not in ("GET", "HEAD") and request.headers.get("x-pilo") != "1")
            or (
                request.headers.get("sec-fetch-site") == "cross-site"
                and request.url.path.startswith("/api")
            )
        ):
            return JSONResponse({"detail": "仅限本机页面操作"}, status_code=403)
        if int(request.headers.get("content-length", "0")) > 48 * 1024 * 1024:
            return JSONResponse({"detail": "文件过大"}, status_code=413)
        res = await call_next(request)
        res.headers["Cache-Control"] = (
            "no-store"
            if not request.url.path.startswith(("/assets/", "/art/"))
            else "public, max-age=86400"
        )
        res.headers["X-Content-Type-Options"] = "nosniff"
        res.headers["Referrer-Policy"] = "no-referrer"
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; object-src 'none'"
        )
        return res

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        cause = exc.errors()[0]
        msg = cause.get("msg", "").removeprefix("Value error, ")
        if not re.search("[一-龥]", msg):
            msg = "请检查填写的内容、长度和时间格式"
        return JSONResponse({"detail": msg}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"app": "pilo.personal", "version": "2.3", "ui": (DIST / "index.html").is_file()}

    @app.get("/api/status")
    async def status():
        return await models.catalog(store.settings())

    @app.get("/api/settings")
    def config():
        return store.settings()

    @app.patch("/api/settings")
    async def configure(data: dict):
        try:
            cfg = Settings.model_validate({**store.settings().model_dump(), **data})
        except ValueError:
            raise HTTPException(422, "这项设置不可用，请检查格式") from None
        check(not cfg.cloud or models.cloud_available(), "尚未配置可用的云端服务", 422)
        check(not cfg.calendar_link or store.settings().calendar_link, "请使用日历授权入口", 403)
        check(cfg.plan_budget >= cfg.plan_rest, "休息时间不能超过可用时间", 422)
        if not cfg.allow_tools:
            cfg.calendar_link = False
            await app.state.weixin.close()
        if not cfg.calendar_link:
            cfg.meeting_quiet = False
        if not cfg.cloud and cfg.model.startswith("cloud:"):
            cfg.model = ""
        if not cfg.allow_plan and hasattr(app.state, "plan"):
            await app.state.plan.close()
        store.configure(cfg)
        return cfg

    @app.get("/api/identity")
    def identity():
        return {"identity": IDENTITY, "boundaries": RULES}

    @app.get("/api/usage")
    def usage():
        return store.rows(
            "SELECT model,count(*) AS turns,sum(prompt) AS input,sum(completion) AS output,sum(cost) AS cost FROM usage GROUP BY model"
        )

    @app.get("/api/activity")
    def activity():
        return store.activity()

    @app.get("/api/memories")
    def get_all():
        return memory.all()

    @app.post("/api/memories")
    def confirm(pref: Memo):
        memory.save(pref)
        return memory.all()

    @app.post("/api/memories/{key}/restore")
    def restore(key: int):
        memory.restore(key)
        return memory.all()

    @app.delete("/api/memories/{key}")
    def forget(key: int):
        memory.forget(key)
        return memory.all()

    @app.post("/api/chat")
    async def legacy(body: Chat):
        """Compatibility for v0.1 integrations. No transcript is saved here."""
        cfg = store.settings()
        transient, skip_context = chat.context_controls(body.message)
        proposed = propose(body.message) if cfg.learning and not skip_context else []
        known = {
            (m["scope"], m["content"])
            for m in (memory.all() if proposed else [])
            if m["enabled"] and (not m["expires"] or m["expires"] > stamp())
        }
        candidates = [p for p in proposed if (p.scope, p.content) not in known]
        if chat.standalone(body.message, proposed):
            return {
                "answer": chat.acknowledgement(body.message, proposed, candidates),
                "used": [],
                "candidates": candidates,
            }
        state = mood(body.message, "自动")
        profile = cfg.personalization and not skip_context and not NEVER.search(body.message)
        used = []
        if profile:
            used = memory.listening_style(body.message) if state == "倾听" else memory.recall(body.message)
        if not profile or PUBLIC.search(body.message):
            cfg = cfg.model_copy(update={"personalization": False})
        system = prompt(cfg, "自动", state, used, private=transient)
        system += cues(body.message, cfg.speech_mode, state, "自动")
        history = [] if skip_context else [t.model_dump() for t in body.history]
        try:
            answer = await generate(
                [
                    {"role": "system", "content": system},
                    *history,
                    {"role": "user", "content": body.message},
                ]
            )
        except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError):
            raise HTTPException(503, "本机模型暂时无法回答，请检查 Ollama。") from None
        if candidates:
            answer = re.sub(
                r"(?:好的[，,。 ]*)?我(?:已(?:经)?|会)?(?:记住了?|记下了?|保存了|存好了)[^。！？\n]*[。！]?",
                "这条偏好仍需你确认。",
                answer,
                count=1,
            )
        return {"answer": answer, "used": used, "candidates": candidates}

    app.state.devices = devices.Devices(app, store, DIST)
    app.state.cleanup.append(app.state.devices.stop)
    app.include_router(devices.routes(app.state.devices))
    app.state.companion = desktop.Companion(store)
    app.state.cleanup.append(app.state.companion.close)
    app.include_router(app.state.companion.routes())
    app.state.plan = plan.Plan(store)
    app.state.cleanup.append(app.state.plan.close)
    app.include_router(plan.routes(store, app.state.plan))
    app.state.weixin = weixin.Inbox(store)
    app.state.cleanup.append(app.state.weixin.close)
    app.include_router(weixin.routes(app.state.weixin))
    app.include_router(actions.routes(store, app.state.plan, app.state.weixin))
    app.include_router(backup.routes(store, app))
    conversation = chat.routes(store, app.state.active_threads)
    app.state.respond = next(r.endpoint for r in conversation.routes if r.path == "/api/stream")
    app.include_router(conversation)
    for module in (today, growth, documents, mac):
        app.include_router(module.routes(store))

    @app.get("/")
    def index():
        check(
            (DIST / "index.html").is_file(), "界面尚未构建。请在项目文件夹双击「启动 Pilo.command」。", 503
        )
        # The initial render only needs the public appearance. Never bake a profile, chats
        # or connection settings into HTML or into the paired phone's static bundle.
        cfg = store.settings()
        paint = Settings(avatar=cfg.avatar, ink_pose=cfg.ink_pose, background=cfg.background)
        picture = "/art/cloud.svg" if cfg.avatar == "classic" else f"/art/pilo-{cfg.portrait()}.webp"
        head = f'<meta name="pilo-appearance" content="{escape(paint.model_dump_json(), quote=True)}">'
        head += f'<link rel="preload" as="image" href="{picture}">'
        html = (DIST / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("</head>", head + "</head>", 1))

    if DIST.exists():
        app.mount("/", StaticFiles(directory=DIST))
    return app
