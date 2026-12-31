"""Human-reviewed actions. Every external write uses the exact immutable preview."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
from datetime import date, timedelta
from typing import Any, Literal
from urllib.parse import urljoin, urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import Field, ValidationError

from . import documents, mac, research
from .documents import Document
from .plan import local_api
from .store import Strict, check, encode, now, stamp, uid

MCP_URL = os.getenv("PILO_MCP_URL", "")
MCP_TOOLS = frozenset(x.strip() for x in os.getenv("PILO_MCP_TOOLS", "").split(",") if x.strip())
TOOLS = {
    **research.KINDS,
    **mac.KINDS,
    "document": "导出文件",
    "email": "生成邮件草稿",
    "calendar": "创建日历文件",
    "wechat": "准备微信草稿",
    "weixin_reply": "回复扫码者本人",
    "web": "读取网页",
    "mcp": "调用 MCP 工具",
    "plan_add": "添加 PlanPilot 任务",
    "plan_update": "修改 PlanPilot 任务",
    "plan_note": "保存 PlanPilot 笔记",
}


class Preview(Strict):
    kind: Literal[
        "github",
        "search",
        "document",
        "email",
        "calendar",
        "wechat",
        "weixin_reply",
        "web",
        "mcp",
        "plan_add",
        "plan_update",
        "plan_note",
        "app",
        "shortcut",
        "calendar_new",
        "calendar_move",
        "mail",
        "front",
    ]
    payload: dict[str, Any]
    request_id: str = Field(default_factory=uid, pattern="^[a-f0-9]{32}$")


class AddTask(Strict):
    title: str = Field(min_length=1, max_length=240)
    date: date
    goalId: str = Field("", max_length=100)
    priority: Literal["low", "medium", "high"] = "medium"


class EditTask(Strict):
    id: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    date: date
    version: int = Field(ge=0)
    done: bool | None = None
    new_date: date | None = None


class AddNote(Strict):
    title: str = Field(min_length=1, max_length=160)
    goalId: str = Field("", max_length=100)
    content: str = Field(min_length=1, max_length=30000)


class Web(Strict):
    url: str = Field(min_length=10, max_length=2000)


class MCP(Strict):
    name: str = Field(min_length=1, max_length=120)
    arguments: dict[str, Any]


class Approval(Strict):
    digest: str = Field(pattern="^[a-f0-9]{64}$")


def digest(row):
    return hashlib.sha256(
        encode([row["id"], row["kind"], row["payload"], row["expires"]]).encode()
    ).hexdigest()


def public(row):
    result = json.loads(row["result"]) if row["result"].startswith("{") else {"summary": row["result"]}
    payload = json.loads(row["payload"])
    payload.pop("owner", None)
    payload.pop("session", None)
    return {**row, "payload": payload, "result": result, "digest": digest(row)}


def validate_url(url):
    try:
        parts = urlsplit(url)
        check(
            parts.scheme == "https"
            and parts.hostname
            and not parts.username
            and not parts.password
            and parts.port in (443, None)
            and not re.search(r"[\s\\\x00-\x1f]", url),
            "请输入普通的 HTTPS 网页地址",
            422,
        )
        host = parts.hostname.encode("idna").decode("ascii")
        check(
            not host.endswith((".local", ".internal", ".localhost"))
            and host != "localhost"
            and "." in host,
            "仅支持公开网页",
            422,
        )
        return host
    except (ValueError, UnicodeError):
        raise HTTPException(422, "网页地址不正确") from None


async def webpage(url):
    from bs4 import BeautifulSoup

    async with httpx.AsyncClient(
        trust_env=False,
        timeout=httpx.Timeout(12, connect=6),
        follow_redirects=False,
        headers={"User-Agent": "Pilo/2 (user-initiated reading)", "Accept-Encoding": "identity"},
    ) as client:
        for _ in range(4):
            host = validate_url(url)
            try:
                choices = await asyncio.wait_for(
                    asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM), 6
                )
                addresses = [ipaddress.ip_address(c[4][0]) for c in choices]
                check(
                    addresses
                    and all(a.is_global and not a.is_multicast and not a.is_unspecified for a in addresses),
                    "只允许访问公开网页",
                    403,
                )
                ip = next((x for x in addresses if x.version == 4), addresses[0])
                pinned = httpx.URL(url).copy_with(host=str(ip))
                async with client.stream(
                    "GET", pinned, headers={"Host": host}, extensions={"sni_hostname": host}
                ) as res:
                    if res.is_redirect and "location" in res.headers:
                        url = urljoin(url, res.headers["location"])
                        continue
                    check(res.is_success, "网页暂时不允许读取，或需要登录。", 422)
                    content_type = res.headers.get("content-type", "").split(";")[0].lower()
                    check(
                        content_type in ("text/html", "text/plain", "application/xhtml+xml"),
                        "这里只读取网页和纯文本",
                        415,
                    )
                    data = bytearray()
                    async for chunk in res.aiter_bytes():
                        check(len(data) + len(chunk) <= 3 * 1024**2, "网页过大，请改用文件导入", 413)
                        data.extend(chunk)
            except (OSError, httpx.HTTPError, TimeoutError):
                raise HTTPException(502, "无法读取网页，请检查网络和网址。") from None
            soup = BeautifulSoup(bytes(data), "html.parser")
            for node in soup.select("script,style,noscript,nav,footer,iframe,template,form,aside,svg"):
                node.decompose()
            title = soup.title.get_text(" ", strip=True)[:140] if soup.title else host
            article = soup.find("article") or soup.find("main") or soup
            value = article.get_text("\n", strip=True)
            check(value, "没有找到可读取的文字", 422)
            return {
                "summary": "已读取公开网页",
                "name": title,
                "text": value[:30000],
                "url": url,
                "undo": False,
            }
    raise HTTPException(422, "网页跳转过多，已停止")


async def mcp_client(call=None):
    check(MCP_TOOLS and local_api(MCP_URL), "请先配置本机 MCP 地址与允许使用的工具名称", 409)
    from mcp.client.session import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    try:
        async with (
            asyncio.timeout(40),
            httpx.AsyncClient(trust_env=False, timeout=35, follow_redirects=False) as http,
            streamable_http_client(MCP_URL, http_client=http) as (read, write, _),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            if call is None:
                result = await client.list_tools()
                return [
                    {
                        "name": tool.name,
                        "description": (tool.description or "")[:600],
                        "schema": tool.inputSchema,
                    }
                    for tool in result.tools
                    if tool.name in MCP_TOOLS
                ]
            result = await client.call_tool(call["name"], call["arguments"])
            return {
                "error": result.isError,
                "text": "\n".join(x.text for x in result.content if x.type == "text")[:30000],
                "summary": "工具返回错误" if result.isError else "已收到 MCP 工具回执",
                "name": call["name"],
                "undo": False,
            }
    except Exception:
        raise HTTPException(502, "未取得本机 MCP 服务回执，请在服务中核对。") from None


async def prepare(plan, kind, values):
    if kind.startswith("plan_"):
        check(plan.connected, "请先连接 PlanPilot", 401)
        owner = plan.user
        if kind == "plan_update":
            change = EditTask.model_validate(values)
            before = await plan.task(change.id, change.date.isoformat(), owner)
            check(before["version"] == change.version, "任务已更新，请刷新后重新选择", 409)
            changes = {}
            if change.done is not None and change.done != before["done"]:
                changes["done"] = change.done
            if change.new_date and change.new_date.isoformat() != before["date"]:
                changes["date"] = change.new_date.isoformat()
            check(changes, "请更改日期或完成状态", 422)
            return {"before": before, "changes": changes, "owner": owner}
        model = AddTask if kind == "plan_add" else AddNote
        return {**model.model_validate(values).model_dump(mode="json"), "owner": owner}
    if kind == "web":
        web = Web.model_validate(values)
        validate_url(web.url)
        return web.model_dump()
    if kind == "mcp":
        tool = MCP.model_validate(values)
        check(tool.name in MCP_TOOLS and local_api(MCP_URL), "该工具不在许可列表", 403)
        check(len(encode(tool.arguments)) <= 25000, "参数过长", 422)
        return {**tool.model_dump(), "server": MCP_URL}
    fixed = {"wechat": "txt", "calendar": "ics", "email": "eml"}
    if kind in fixed:
        values = {**values, "format": fixed[kind]}
    doc = Document.model_validate(values)
    if doc.format == "ics":
        check(doc.start and doc.start.tzinfo, "请选择日历时间", 422)
    return doc.model_dump(mode="json")


def routes(store, plan, inbox=None):
    api = APIRouter(prefix="/api")

    @api.get("/tools")
    def catalog():
        return {
            "names": TOOLS,
            "search": bool(research.SEARCH_TOKEN),
            "vision": documents.VISION.exists(),
            "asr": documents.asr_available(),
            "mcp": bool(local_api(MCP_URL) and MCP_TOOLS),
            "plan": plan.connected,
        }

    @api.get("/mcp/tools")
    async def mcp_tools():
        check(store.settings().allow_tools, "工具已停用", 403)
        return await mcp_client()

    @api.get("/actions")
    def list_actions():
        store.run("UPDATE actions SET state='expired' WHERE state='pending' AND expires<?", stamp())
        return [public(r) for r in store.rows("SELECT * FROM actions ORDER BY created DESC LIMIT 100")]

    @api.post("/actions")
    async def preview(body: Preview):
        check(store.settings().allow_tools, "工具已停用", 403)
        try:
            if body.kind in research.KINDS:
                payload = research.prepare(body.kind, body.payload)
            elif body.kind == "weixin_reply":
                check(inbox, "微信还没有安装", 409)
                payload = inbox.prepare(body.payload)
            else:
                payload = (
                    await mac.prepare(store, body.kind, body.payload)
                    if body.kind in mac.KINDS
                    else await prepare(plan, body.kind, body.payload)
                )
        except ValidationError:
            raise HTTPException(422, "请填写完整的操作内容并检查时间和格式。") from None
        t = now()
        value = encode(payload)
        with store.db(write=True) as db:
            existing = db.execute("SELECT * FROM actions WHERE id=?", (body.request_id,)).fetchone()
            if existing:
                check(
                    existing["kind"] == body.kind and existing["payload"] == value,
                    "请求编号已用于其他内容",
                    409,
                )
                return public(dict(existing))
            db.execute(
                """INSERT INTO actions(id,kind,payload,state,label,created,expires) VALUES(?,?,?,'pending',?,?,?)""",
                (
                    body.request_id,
                    body.kind,
                    value,
                    TOOLS[body.kind],
                    stamp(t),
                    stamp(t + timedelta(minutes=15)),
                ),
            )
            store.note("预览", body.request_id, TOOLS[body.kind], db=db)
            return public(
                dict(db.execute("SELECT * FROM actions WHERE id=?", (body.request_id,)).fetchone())
            )

    @api.post("/actions/{key}/reject")
    def reject(key: str):
        with store.db(write=True) as db:
            check(
                db.execute(
                    "UPDATE actions SET state='rejected' WHERE id=? AND state='pending'", (key,)
                ).rowcount,
                "预览已处理",
                409,
            )
            store.note("拒绝", key, "放弃一项操作", db=db)
        return {"ok": True}

    @api.post("/actions/{key}/approve")
    async def approve(key: str, body: Approval):
        check(store.settings().allow_tools, "工具已停用", 403)
        with store.db(write=True) as db:
            row = db.execute("SELECT * FROM actions WHERE id=?", (key,)).fetchone()
            check(row)
            check(digest(row) == body.digest, "预览内容已更改", 409)
            if row["state"] == "done":
                return public(dict(row))
            check(
                row["state"] == "pending" and row["expires"] >= stamp(),
                "预览已过期或已处理，请重新预览",
                409,
            )
            db.execute("UPDATE actions SET state='running' WHERE id=?", (key,))
        kind = row["kind"]
        payload = json.loads(row["payload"])
        outcome = "unknown"
        result = {"summary": "操作中断，请先核对实际结果。"}
        try:
            if kind in research.KINDS:
                result = await (research.github(payload) if kind == "github" else research.search(payload))
            elif kind == "weixin_reply":
                result = await inbox.send(payload, key)
            elif kind in mac.KINDS:
                result = await mac.perform(store, kind, payload)
            elif kind.startswith("plan_"):
                result = await plan.perform(kind, payload)
            elif kind == "mcp":
                check(
                    payload["name"] in MCP_TOOLS and payload["server"] == MCP_URL, "MCP 配置已经改变", 409
                )
                result = await mcp_client(payload)
            elif kind == "web":
                result = await webpage(payload["url"])
            else:
                doc = Document.model_validate(payload)
                content = await asyncio.to_thread(documents.render, doc)
                result = {
                    "summary": "草稿可复制，未发送。" if kind == "wechat" else "文件已生成，可以下载。",
                    "size": len(content),
                    "undo": False,
                }
            outcome = "failed" if result.get("error") else "done"
        except HTTPException as exc:
            outcome = (
                "failed"
                if exc.status_code < 500 or kind in ("web", "search", "github", "front", "mail")
                else "unknown"
            )
            result = {"summary": str(exc.detail)}
        except Exception:
            outcome = (
                "failed"
                if not (kind in ("mcp", "weixin_reply") or kind.startswith("plan_") or kind in mac.KINDS)
                else "unknown"
            )
            result = {"summary": "未完成操作，请核对内容与服务状态。"}
        finally:
            with store.db(write=True) as db:
                db.execute("UPDATE actions SET state=?,result=? WHERE id=?", (outcome, encode(result), key))
                store.note("采纳" if outcome == "done" else "执行异常", key, TOOLS[kind], db=db)
        return public(store.row("SELECT * FROM actions WHERE id=?", key))

    @api.post("/actions/{key}/undo")
    async def undo(key: str):
        check(store.settings().allow_tools, "工具已停用", 403)
        with store.db(write=True) as db:
            row = db.execute("SELECT * FROM actions WHERE id=?", (key,)).fetchone()
            check(
                row
                and row["state"] == "done"
                and not row["undone"]
                and row["kind"] in ("plan_add", "plan_update", "calendar_new", "calendar_move"),
                "这项操作无法再次撤销",
                409,
            )
            db.execute("UPDATE actions SET state='running' WHERE id=?", (key,))
        try:
            if row["kind"].startswith("calendar_"):
                await mac.undo(store, row["kind"], json.loads(row["payload"]), json.loads(row["result"]))
            else:
                await plan.undo(row["kind"], json.loads(row["payload"]), json.loads(row["result"]))
        except HTTPException as exc:
            store.run(
                "UPDATE actions SET state=? WHERE id=?", "done" if exc.status_code < 500 else "unknown", key
            )
            raise
        except BaseException:
            store.run("UPDATE actions SET state='unknown' WHERE id=?", key)
            raise
        with store.db(write=True) as db:
            db.execute("UPDATE actions SET state='undone',undone=1 WHERE id=?", (key,))
            store.note("撤销", key, TOOLS[row["kind"]], db=db)
        return {"ok": True}

    @api.get("/actions/{key}/file")
    def download(key: str):
        row = store.row("SELECT * FROM actions WHERE id=?", key)
        check(row and row["state"] == "done" and row["kind"] in ("document", "calendar", "email", "wechat"))
        doc = Document.model_validate_json(row["payload"])
        return Response(
            documents.render(doc),
            media_type=documents.MIME[doc.format],
            headers={"Content-Disposition": f'attachment; filename="Pilo.{doc.format}"'},
        )

    @api.delete("/actions/{key}")
    def remove(key: str):
        with store.db(write=True) as db:
            check(
                db.execute("DELETE FROM actions WHERE id=? AND state!='running'", (key,)).rowcount,
                "找不到记录，或操作正在运行",
                409,
            )
            db.execute("DELETE FROM events WHERE ref=?", (key,))
        return {"ok": True}

    return api
