"""Authenticated PlanPilot API client. Neither its ORM nor its storage is imported."""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field, SecretStr

from . import workload
from .store import Strict, check

BASE = os.getenv("PILO_PLANPILOT_URL", "http://127.0.0.1:8000").rstrip("/")
RUNS = "/api/v2/agent/runs"


def local_api(url):
    target = urlsplit(url)
    return (
        target.hostname in ("localhost", "127.0.0.1", "::1")
        and target.scheme in ("http", "https")
        and not target.username
        and not target.password
        and not target.query
        and not target.fragment
    )


class Login(BaseModel):
    identifier: str = Field(min_length=1, max_length=200)
    password: SecretStr = Field(min_length=1, max_length=500)


class PlanRequest(Strict):
    request: str = Field(min_length=2, max_length=2000)
    goal_id: str | None = Field(None, max_length=100)
    mode: Literal["action", "investigation"] = "action"


class Review(Strict):
    approval_id: str = Field(min_length=1, max_length=120)
    change_hash: str = Field(min_length=1, max_length=256)
    change_set_version: int = Field(ge=1)
    run_state_version: int = Field(ge=0)
    high_risk_confirmed: bool = False


class Plan:
    def __init__(self, store, base=BASE, transport=None):
        self.base = base
        self.store = store
        self.user = None
        self.name = None
        self.client = None
        self.transport = transport
        self.lock = asyncio.Lock()

    @property
    def connected(self):
        return bool(self.user and self.client and self.store.settings().allow_plan)

    def client_for(self):
        check(local_api(self.base), "只连接本机 PlanPilot 服务", 403)
        return httpx.AsyncClient(
            base_url=self.base,
            trust_env=False,
            timeout=httpx.Timeout(25, connect=3),
            transport=self.transport,
        )

    async def close(self):
        async with self.lock:
            if self.client:
                await self.client.aclose()
            self.client = self.user = self.name = None

    async def login(self, credentials):
        check(self.store.settings().allow_plan, "请先允许连接 PlanPilot", 403)
        async with self.lock:
            client = self.client_for()
            try:
                res = await client.post(
                    "/api/v1/auth/login",
                    json={
                        "identifier": credentials.identifier.strip(),
                        "password": credentials.password.get_secret_value(),
                        "remember_me": False,
                    },
                )
                check(res.is_success, "PlanPilot 登录失败，请检查本机账号和密码。", 401)
                who = (await client.get("/api/v1/auth/me")).raise_for_status().json()
                check(who.get("id"), "没有收到有效的登录信息", 502)
            except Exception as e:
                await client.aclose()
                if isinstance(e, HTTPException):
                    raise
                raise HTTPException(502, "连接不到本机 PlanPilot，请检查后端地址和运行状态。") from None
            if self.client:
                await self.client.aclose()
            self.client = client
            self.user = who["id"]
            self.name = who.get("username") or "已连接"
        return {"connected": True, "name": self.name}

    async def call(self, method, path, *, body=None, params=None, owner=None):
        async with self.lock:
            client = self.client
            check(self.connected and client, "请在工具中连接 PlanPilot", 401)
            check(owner is None or owner == self.user, "PlanPilot 账号已变更，请重新预览", 409)

            def headers():
                return {"X-CSRF-Token": client.cookies.get("pp_csrf", "")} if method != "GET" else {}

            async def run():
                return await client.request(method, path, headers=headers(), json=body, params=params)

            try:
                res = await run()
                if res.status_code == 401:
                    refreshed = await client.post(
                        "/api/v1/auth/refresh", headers={"X-CSRF-Token": client.cookies.get("pp_csrf", "")}
                    )
                    if refreshed.is_success and refreshed.json().get("user", {}).get("id") == self.user:
                        res = await run()
                    else:
                        self.user = self.name = None
                        raise HTTPException(401, "PlanPilot 会话已结束，请重新连接")
                if res.status_code in (409, 412):
                    raise HTTPException(409, "PlanPilot 中的数据有变化，请刷新预览")
                if res.status_code == 404:
                    raise HTTPException(404, "在 PlanPilot 中没有找到这条记录")
                check(
                    res.is_success,
                    "PlanPilot 未接受这项请求，请检查权限和内容。",
                    422 if 400 <= res.status_code < 500 else 502,
                )
                return res.json() if res.content else None
            except (httpx.HTTPError, ValueError, KeyError):
                raise HTTPException(502, "没有收到 PlanPilot 的完整回执，请先核对结果。") from None

    async def tasks(self, day, owner=None):
        rows = await self.call("GET", "/api/v1/tasks", params={"date": str(day)}, owner=owner)
        return [
            {
                k: r.get(k)
                for k in (
                    "id",
                    "title",
                    "date",
                    "goalId",
                    "goalTitle",
                    "done",
                    "status",
                    "priority",
                    "version",
                    "estimatedMinutes",
                    "actualMinutes",
                )
            }
            for r in rows
        ]

    async def task(self, key, day, owner):
        found = next((t for t in await self.tasks(day, owner) if t["id"] == key), None)
        check(found and found["date"] == day, "任务日期或内容已变化，请重新预览", 409)
        return found

    async def perform(self, kind, payload):
        owner = payload["owner"]
        if kind == "plan_add":
            body = {"title": payload["title"], "date": payload["date"], "priority": payload["priority"]}
            if payload.get("goalId"):
                body["goalId"] = payload["goalId"]
            out = await self.call("POST", "/api/v1/tasks/inbox", body=body, owner=owner)
            item = await self.task(out["id"], body["date"], owner)
            check(
                item["title"] == body["title"] and item["version"] == out["version"],
                "新任务回读不一致，请到 PlanPilot 核对",
                502,
            )
            return {"summary": "已在 PlanPilot 创建并核对任务", "item": item, "undo": True}
        if kind == "plan_update":
            old = payload["before"]
            current = await self.task(old["id"], old["date"], owner)
            check(current["version"] == old["version"], "任务已被修改，请重新预览", 409)
            updates = payload["changes"]
            result = await self.call(
                "PATCH",
                "/api/v1/tasks/" + old["id"],
                body={**updates, "expectedVersion": old["version"]},
                owner=owner,
            )
            item = await self.task(old["id"], updates.get("date", old["date"]), owner)
            check(
                item["version"] == result["version"] and all(item[k] == v for k, v in updates.items()),
                "修改已提交，回读不一致，请到 PlanPilot 核对",
                502,
            )
            return {"summary": "已更新并核对 PlanPilot 任务", "item": item, "undo": True}
        if kind == "plan_note":
            body = {
                "title": payload["title"],
                "content": payload["content"],
                "noteType": "quick_note",
                "goalId": payload.get("goalId") or None,
            }
            result = await self.call("POST", "/api/v1/knowledge/notes", body=body, owner=owner)
            item = await self.call("GET", "/api/v1/knowledge/notes/" + result["id"], owner=owner)
            check(
                item["title"] == body["title"] and item["content"] == body["content"],
                "笔记已提交，请在 PlanPilot 核对内容",
                502,
            )
            return {
                "summary": "已在 PlanPilot 保存并核对笔记",
                "item": {"id": item["id"], "title": item["title"]},
                "undo": False,
            }
        raise HTTPException(422, "不支持这项操作")

    async def undo(self, kind, payload, result):
        owner = payload["owner"]
        item = result["item"]
        latest = await self.task(item["id"], item["date"], owner)
        check(latest["version"] == item["version"], "任务已经变化，已停止撤销", 409)
        if kind == "plan_add":
            await self.call(
                "DELETE",
                "/api/v1/tasks/" + item["id"],
                params={"expected_version": item["version"]},
                owner=owner,
            )
            check(
                not any(t["id"] == item["id"] for t in await self.tasks(item["date"], owner)),
                "无法确认删除结果",
                502,
            )
        elif kind == "plan_update":
            await self.perform(
                kind,
                {
                    "owner": owner,
                    "before": latest,
                    "changes": {k: payload["before"][k] for k in payload["changes"]},
                },
            )
        else:
            raise HTTPException(409, "此操作不支持撤销")


def routes(store, plan):
    api = APIRouter(prefix="/api/plan")

    @api.get("/status")
    async def state():
        return {
            "enabled": store.settings().allow_plan,
            "connected": plan.connected,
            "name": plan.name if plan.connected else None,
            "address": plan.base if local_api(plan.base) else "仅支持本机接口",
        }

    @api.post("/login")
    async def login(body: Login):
        return await plan.login(body)

    @api.post("/logout")
    async def logout():
        if plan.connected:
            with contextlib.suppress(HTTPException):
                await plan.call("POST", "/api/v1/auth/logout")
        await plan.close()
        return {"ok": True}

    @api.get("/tasks")
    async def tasks(date: date):
        return await plan.tasks(date)

    @api.get("/goals")
    async def goals():
        rows = await plan.call("GET", "/api/v1/goals")
        return [{"id": g["id"], "title": g["title"], "status": g.get("status", "")} for g in rows]

    @api.get("/workload")
    async def load(day: date, budget: int = Query(0, ge=0, le=1440), rest: int = Query(0, ge=0, le=720)):
        check(rest <= budget, "预留时间不能超过可用时间", 422)
        data = await workload.snapshot(plan, day, budget, rest)
        return {**data, "overview": workload.overview(data), "weekly": workload.overview(data, True)}

    @api.get("/goals/{key}")
    async def goal_detail(key: str):
        check(re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", key), "无效项目", 422)
        owner = plan.user
        ref = "/api/v1/goals/" + key
        goal = await plan.call("GET", ref, owner=owner)
        progress = await plan.call("GET", ref + "/progress", owner=owner)
        tasks = await plan.call("GET", ref + "/tasks", owner=owner)
        return {
            "project": {
                k: goal.get(k)
                for k in (
                    "id",
                    "title",
                    "description",
                    "deadline",
                    "status",
                    "daily_hours",
                    "work_schedule",
                )
            },
            "progress": progress,
            "tasks": workload.selected(tasks, "id title date status"),
        }

    @api.get("/search")
    async def search(q: str = Query(min_length=1, max_length=500)):
        return await plan.call("GET", "/api/v1/knowledge/search", params={"q": q, "limit": 8})

    @api.post("/runs")
    async def new_run(body: PlanRequest):
        check(store.settings().allow_tools, "工具已关闭", 403)
        result = await plan.call("POST", RUNS, body=body.model_dump())
        store.note("PlanPilot", result["id"], "已发起预览")
        return result

    def endpoint(key):
        check(re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", key), "无效的操作编号", 422)
        return RUNS + "/" + key

    @api.get("/runs")
    async def runs():
        return await plan.call("GET", RUNS, params={"limit": 12})

    @api.get("/runs/{key}")
    async def read(key: str):
        return await plan.call("GET", endpoint(key))

    @api.post("/runs/{key}/review")
    async def review(key: str, body: Review, accept: bool):
        check(not accept or store.settings().allow_tools, "工具已关闭", 403)
        owner = plan.user
        ref = endpoint(key)
        latest = await plan.call("GET", ref, owner=owner)
        ap = next(
            (x for x in latest["approvals"] if x["id"] == body.approval_id and x["status"] == "pending"),
            None,
        )
        check(
            ap
            and ap["change_hash"] == body.change_hash
            and ap["change_set_version"] == body.change_set_version
            and latest["state_version"] == body.run_state_version,
            "预览已变化，请重新核对",
            409,
        )
        result = await plan.call(
            "POST",
            ref + ("/approve" if accept else "/reject"),
            body=body.model_dump() if accept else {"approval_id": body.approval_id},
            owner=owner,
        )
        store.note("采纳" if accept else "拒绝", key, "已将审批结果交回 PlanPilot")
        return result

    @api.post("/runs/{key}/undo")
    async def undo(key: str):
        check(store.settings().allow_tools, "工具已关闭", 403)
        result = await plan.call("POST", endpoint(key) + "/undo")
        store.note("撤销", key, "向 PlanPilot 提交撤销请求")
        return result

    return api
