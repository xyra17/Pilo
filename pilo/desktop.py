"""The floating companion gets only a look, a transient state, and an unread flag."""

from __future__ import annotations

import asyncio
import os
import platform
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request

from .store import Strict, check, now

BINARY = Path(__file__).resolve().parent.parent / "build/PiloCompanion"


class Presence(Strict):
    state: Literal["idle", "listening", "thinking", "working", "success", "sleeping", "waiting", "error"]


class Companion:
    def __init__(self, store):
        self.store = store
        self.proc = None
        self.guard = asyncio.Lock()
        self.state = "idle"
        self.expires = 0

    def status(self):
        return {
            "available": platform.system() == "Darwin" and os.access(BINARY, os.X_OK),
            "running": self.proc is not None and self.proc.poll() is None,
        }

    def emit(self, state):
        self.state = state
        self.expires = time.monotonic() + {
            "success": 4,
            "error": 7,
            "thinking": 150,
            "listening": 120,
            "working": 120,
        }.get(state, 30)

    async def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                await asyncio.to_thread(self.proc.wait, 3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                await asyncio.to_thread(self.proc.wait)
        self.proc = None

    def routes(self):
        api = APIRouter(prefix="/api/desktop")

        @api.get("")
        async def status():
            return self.status()

        @api.get("/badges")
        async def badges():
            # No reminder titles or private message content reach the notification center.
            return [
                r["id"]
                for r in self.store.rows(
                    "SELECT id FROM notices WHERE read=0 ORDER BY created DESC LIMIT 100"
                )
            ]

        @api.post("/open")
        async def launch(request: Request):
            async with self.guard:
                return await open_companion(request)

        async def open_companion(request):
            state = self.status()
            if state["running"]:
                return state
            check(state["available"], "请先构建 Mac 桌面伙伴", 503)
            port = request.scope["server"][1]
            check(isinstance(port, int) and 0 < port <= 65535, "服务地址不可用", 503)
            try:
                self.proc = await asyncio.to_thread(
                    subprocess.Popen,
                    [str(BINARY), f"http://127.0.0.1:{port}"],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                await asyncio.sleep(0.25)
                check(self.status()["running"], "Mac 暂时无法显示桌面伙伴", 503)
            except OSError:
                raise HTTPException(503, "启动桌面伙伴失败") from None
            return self.status()

        @api.post("/close")
        async def close():
            async with self.guard:
                await self.close()
            return self.status()

        @api.post("/state")
        async def update(body: Presence):
            self.emit(body.state)
            return {"ok": True}

        @api.get("/state")
        async def state():
            cfg = self.store.settings()
            active = self.state if time.monotonic() < self.expires else "idle"
            if cfg.focus_until and datetime.fromisoformat(cfg.focus_until) > now() and active == "idle":
                active = "working"
            return {
                "avatar": cfg.portrait(active),
                "state": active,
                "unread": bool(self.store.row("SELECT 1 FROM notices WHERE read=0 LIMIT 1")),
            }

        return api
