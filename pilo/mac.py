"""Narrow native capabilities. No arbitrary shell strings, paths or silent TCC requests."""

from __future__ import annotations

import asyncio
import json
import os
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import Field, field_validator

from .store import Strict, check, encode, stamp
from .today import TZ

BIN = Path(__file__).resolve().parent.parent / "build/pilo-calendar"
APPS = {
    "日历": "com.apple.iCal",
    "备忘录": "com.apple.Notes",
    "提醒事项": "com.apple.reminders",
    "访达": "com.apple.finder",
    "邮件": "com.apple.mail",
    "Safari": "com.apple.Safari",
    "系统计算器": "com.apple.calculator",
    "快捷指令": "com.apple.shortcuts",
    "预览": "com.apple.Preview",
    "微信": "com.tencent.xinWeChat",
    "VS Code": "com.microsoft.VSCode",
    "Chrome": "com.google.Chrome",
}
SHORTCUTS = tuple(
    dict.fromkeys(
        s.strip()
        for s in os.environ.get("PILO_SHORTCUTS", "").split(",")
        if s.strip()
        and len(s.strip()) <= 120
        and not s.strip().startswith("-")
        and not re.search(r"[\r\n]", s)
    )
)
KINDS = {
    "calendar_new": "写入 Mac 日历",
    "calendar_move": "调整个人日程",
    "app": "打开 Mac 应用",
    "shortcut": "运行快捷指令",
    "mail": "读取已选邮件",
    "front": "识别前台应用",
}
MEETING_NAMES = "安排|会议|开会|约会|日历|日程"


class NativeEvent(Strict):
    id: str = Field("", max_length=700)
    calendar_id: str = Field("", max_length=700)
    title: str = Field("", max_length=300)
    start: datetime
    end: datetime
    original: date | None = None
    version: float | None = None

    @field_validator("start", "end")
    @classmethod
    def dated(cls, v):
        if v.tzinfo is None:
            raise ValueError("需要带时区的时间")
        return v.replace(microsecond=0)


class Named(Strict):
    name: str = Field(min_length=1, max_length=120)


async def run(args, data=b"", limit_seconds=20):
    try:
        p = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        raise HTTPException(503, "此 Mac 还没有可用的系统组件。") from None
    try:
        out, _ = await asyncio.wait_for(p.communicate(data), limit_seconds)
    except (TimeoutError, asyncio.CancelledError) as exc:
        if p.returncode is None:
            p.kill()
            await p.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise HTTPException(504, "没有收到 Mac 的完整回执，请在系统里核对后再操作。") from None
    check(not p.returncode, "系统未返回成功回执。请检查应用和系统权限。", 502)
    return out


async def bridge(op, **kw):
    check(available(), "需要安装本机日历组件", 503)
    raw = await run([str(BIN)], encode({"action": op, **kw}).encode(), 90 if op == "request" else 12)
    try:
        value = json.loads(raw)
        if value.get("error"):
            raise HTTPException(502 if value.get("unknown") else 409, value["error"])
        return value
    except (TypeError, ValueError, AttributeError):
        raise HTTPException(502, "未能核对系统日历返回的结果。") from None


def available():
    return sys.platform == "darwin" and os.access(BIN, os.X_OK)


def authorized(store):
    cfg = store.settings()
    check(cfg.allow_tools and cfg.calendar_link, "请先在「工具 › 我的 Mac」中授权日历", 403)


async def day_view(store, day):
    authorized(store)
    start = datetime.combine(day, time.min, tzinfo=TZ)
    data = await bridge("day", start=stamp(start), end=stamp(start + timedelta(days=1)))
    authorized(store)
    return data


async def busy(store, at):
    cfg = store.settings()
    if not (cfg.calendar_link and cfg.allow_tools and cfg.meeting_quiet):
        return False
    try:
        return bool((await bridge("busy", start=stamp(at), end=stamp(at + timedelta(minutes=1))))["busy"])
    except (HTTPException, KeyError):
        # When the user opts in to meeting silence, unresolved state stays quiet.
        return True


def clean_event(event):
    return {
        k: event[k]
        for k in (
            "id",
            "title",
            "calendar_id",
            "calendar",
            "start",
            "end",
            "all_day",
            "version",
            "busy",
            "editable",
        )
    }


async def prepare(store, kind, values):
    check(sys.platform == "darwin", "这项功能需要在 Mac 上运行", 409)
    if kind == "app" or kind == "shortcut":
        name = Named.model_validate(values).name
        check(name in (APPS if kind == "app" else SHORTCUTS), "不在你允许使用的列表里", 403)
        return {"name": name}
    if kind in ("mail", "front"):
        check(not values, "此操作不接受参数", 422)
        return {"name": "邮件应用中选中的一封邮件" if kind == "mail" else "确认 3 秒后读取当前应用名称"}
    v = NativeEvent.model_validate(values)
    check(v.end > v.start and v.end - v.start <= timedelta(days=1), "请检查事件的起止时间", 422)
    day = v.start.astimezone(TZ).date()
    data = await day_view(store, day if kind == "calendar_new" else v.original or day)
    target = {"start": stamp(v.start), "end": stamp(v.end)}
    if kind == "calendar_new":
        c = next((item for item in data["calendars"] if item["id"] == v.calendar_id), None)
        check(c and v.title and not v.id, "请选择可用日历并填写标题", 422)
        return {
            **target,
            "calendar_id": c["id"],
            "calendar": c["title"],
            "account": c.get("account", ""),
            "title": v.title,
        }
    before = next(
        (item for item in data["events"] if item["id"] == v.id and item["version"] == v.version), None
    )
    check(before and before["editable"], "已变更或不是可调整的单次个人日程", 409)
    check(
        v.start != datetime.fromisoformat(before["start"])
        or v.end != datetime.fromisoformat(before["end"]),
        "日程时间没有变化",
        422,
    )
    return {**target, "before": clean_event(before), "title": before["title"]}


def classify_mail(subject, text):
    sample = (subject + " " + text[:2000]).casefold()
    for name, pattern in (
        ("日程", "邀请|日程|会议|开会|约见|邀约|meeting|invitation"),
        ("待处理", "请确认|请回复|请提供|审批|截止|请审阅|需处理|please review|action required|deadline"),
        ("账单", "账单|对账|发票|receipt|invoice"),
        ("订阅", "退订|订阅|unsubscribe|newsletter"),
    ):
        if re.search(pattern, sample):
            return name
    return "来信"


MAIL_SCRIPT = """
tell application "Mail"
    if not running then return ""
    set sel to selection
    if (count of sel) is not 1 then return ""
    set chosen to item 1 of sel
    set mailSubject to subject of chosen as text
    set mailFrom to sender of chosen as text
    set mailText to content of chosen as text
    if length of mailText > 25000 then set mailText to text 1 thru 25000 of mailText
    return mailSubject & linefeed & mailFrom & linefeed & mailText
end tell
"""
FRONT_SCRIPT = 'ObjC.import("AppKit"); $.NSWorkspace.sharedWorkspace.frontmostApplication.localizedName.js'


async def perform(store, kind, payload):
    check(store.settings().allow_tools, "工具已关闭", 403)
    if kind.startswith("calendar_"):
        authorized(store)
        item = (await bridge("create" if kind == "calendar_new" else "move", **payload))["item"]
        return {
            "summary": "已写入并核对 Mac 日历",
            "item": clean_event(item),
            "undo": bool(item.get("editable")),
        }
    if kind == "app":
        check(payload["name"] in APPS, "应用未获允许", 403)
        await run(["/usr/bin/open", "-b", APPS[payload["name"]]])
        return {"summary": "Mac 已接受打开「" + payload["name"] + "」的请求", "undo": False}
    if kind == "shortcut":
        check(payload["name"] in SHORTCUTS, "快捷指令不在允许列表中", 403)
        await run(["/usr/bin/shortcuts", "run", payload["name"]], limit_seconds=120)
        return {"summary": "快捷指令已运行完毕，具体结果请在对应应用查看。", "undo": False}
    if kind == "mail":
        source = (await run(["/usr/bin/osascript", "-e", MAIL_SCRIPT], limit_seconds=90)).decode().strip()
        check(source and source.count("\n") >= 2, "请在 Mac 的邮件应用中选中一封有正文的邮件。", 422)
        subject, author, content = source.split("\n", 2)
        tag = classify_mail(subject, content)
        return {
            "summary": "已读取一封邮件 · " + tag,
            "name": subject[:140] or "未命名邮件",
            "category": tag,
            "text": f"主题　{subject}\n发件人　{author}\n\n" + content[:25000],
            "undo": False,
        }
    if kind == "front":
        await asyncio.sleep(3)
        check(store.settings().allow_tools, "工具已关闭", 403)
        name = (
            (await run(["/usr/bin/osascript", "-l", "JavaScript", "-e", FRONT_SCRIPT]))
            .decode()
            .strip()[:180]
        )
        check(name, "没有找到前台应用", 422)
        return {
            "summary": "识别到 " + name,
            "text": "当时使用的应用是 " + name,
            "name": name,
            "undo": False,
        }
    raise HTTPException(422, "此操作不可用")


async def undo(store, kind, payload, result):
    authorized(store)
    check(result["undo"] and result["item"]["editable"], "无法撤销此项日历操作", 409)
    current = result["item"]
    if kind == "calendar_new":
        await bridge("remove-created", before=current)
    elif kind == "calendar_move":
        old = payload["before"]
        await bridge("move", before=current, start=old["start"], end=old["end"])
    else:
        raise HTTPException(409, "不支持此操作")


def routes(store):
    api = APIRouter(prefix="/api/mac")

    @api.get("")
    async def status():
        return {
            "available": sys.platform == "darwin",
            "calendar": available(),
            "apps": list(APPS) if sys.platform == "darwin" else [],
            "shortcuts": list(SHORTCUTS),
            "linked": store.settings().calendar_link,
        }

    @api.post("/calendar/connect")
    async def connect():
        check(store.settings().allow_tools, "工具已关闭", 403)
        res = await bridge("request")
        check(
            res.get("authorization") == "full",
            "尚未授权。请在「系统设置 › 隐私与安全性 › 日历」中允许完整访问。",
            403,
        )
        cfg = store.settings()
        check(cfg.allow_tools, "工具已关闭", 403)
        store.configure(cfg.model_copy(update={"calendar_link": True}))
        return {"linked": True}

    @api.get("/calendar")
    async def day(day: date):
        return await day_view(store, day)

    return api
