"""One response per turn. Only successfully completed, non-private turns are persisted."""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Literal

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import Field, model_validator

from . import grounding, intents, models, recap, workload
from .growth import select_skill
from .memory import (
    NEVER,
    NO_HISTORY,
    OFF_RECORD,
    PREFIX,
    PUBLIC,
    QUOTED,
    SENSITIVE,
    SEPARATE,
    TEMP,
    Memory,
    candidates_for,
    scene,
)
from .persona import mood, prompt
from .persona.language import SCENES, cues
from .store import SpeechMode, Strict, check, encode, now, stamp, uid
from .today import TZ, parse_reminder

Mode = Literal["自动", "倾听", "参谋", "专注", "创作"]


class Exchange(Strict):
    question: str = Field(min_length=1, max_length=16000)
    answer: str = Field(min_length=1, max_length=50000)
    practice_scene: int | None = Field(None, ge=0, lt=len(SCENES))


class Attachment(Strict):
    name: str = Field(min_length=1, max_length=240)
    text: str = Field(min_length=1, max_length=60000)


class Message(Strict):
    message: str = Field(min_length=1, max_length=12000)
    thread: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    replace: str | None = Field(None, pattern="^[a-f0-9]{32}$")
    temporary: bool = False
    history: list[Exchange] = Field(default_factory=list, max_length=8)
    mode: Mode = "自动"
    model: str = Field("", max_length=128, pattern="^[A-Za-z0-9_./:-]*$")
    files: list[Attachment] = Field(default_factory=list, max_length=6)
    share: bool = False
    spoken: bool = False
    speech_mode: SpeechMode | None = None
    practice_scene: int | None = Field(None, ge=0, lt=len(SCENES))

    @model_validator(mode="after")
    def constraints(self):
        if self.practice_scene is not None and self.speech_mode != "英语陪练":
            raise ValueError("请先进入英语陪练")
        if self.practice_scene is not None and self.files:
            raise ValueError("英语场景练习不使用附件")
        if self.temporary and (self.thread or self.replace):
            raise ValueError("临时会话必须和历史分开")
        if self.history and not self.temporary:
            raise ValueError("本机记录请按会话读取")
        if self.replace and not self.thread:
            raise ValueError("请指定原对话")
        return self


class ThreadEdit(Strict):
    title: str | None = Field(None, min_length=1, max_length=120)
    pinned: bool | None = None


class Dismiss(Strict):
    which: str = Field(min_length=1, max_length=800)


class Feedback(Strict):
    rating: Literal[-1, 0, 1]
    feedback: str = Field("", max_length=600)


def context_controls(message, temporary=False):
    """Distinguish a request not to save from a request to ignore prior context."""
    direct = QUOTED.sub("", message)
    transient = not temporary and bool(OFF_RECORD.search(direct))
    return transient, transient or bool(NO_HISTORY.search(direct))


def standalone(message, proposed):
    parts = [s.strip() for s in SEPARATE.split(re.sub(r"记住[，,：: ]+", "记住", message)) if s.strip()]
    return bool(
        parts
        and (PREFIX.match(message) or proposed)
        and all(
            PREFIX.match(p)
            or re.match("以后|今后|往后|从现在起", p)
            or (TEMP.search(p) and re.search("不用|不必|不要|不列", p))
            for p in parts
        )
        and not re.search("帮我写|帮我做|帮我查|[？?]", message)
    )


def acknowledgement(message, proposed, candidates):
    if candidates:
        if any(isinstance(m, dict) and m.get("kind", "偏好") != "偏好" for m in candidates):
            return "我把要记的内容整理好了。你可以改一下类别、日期和适用范围，再决定要不要记住。"
        return "确认后，我会在选定的场景里参考这条偏好。" + (
            "这次的例外只留在当前对话里。" if TEMP.search(message) else ""
        )
    if proposed:
        return "这条内容已经在记忆里了。"
    return "这次没有保存。请把要记的事单独说一句，避开敏感信息和临时要求。"


def shareable(rows, question):
    """Do not mix personal conversation with an outward-facing draft."""
    if not PUBLIC.search(question):
        return rows
    allowed = []
    scope = scene(question)
    for row in reversed(rows):
        q = row["question"]
        if (
            not PUBLIC.search(q)
            or scene(q) != scope
            or SENSITIVE.search(q)
            or NEVER.search(q)
            or row.get("meta", {}).get("mood") == "倾听"
        ):
            break
        allowed.append(row)
    return list(reversed(allowed))


def context_history(rows, limit=9500):
    budget = limit
    chosen = []
    for item in reversed(rows):
        q = item["question"]
        a = item["answer"]
        if len(q) + len(a) > budget:
            if not chosen and budget > 1200:
                chosen.append((q[: budget // 3], a[: budget // 2]))
            break
        chosen.append((q, a))
        budget -= len(q) + len(a)
    return [
        {"role": role, "content": text}
        for q, a in reversed(chosen)
        for role, text in (("user", q), ("assistant", a))
    ]


def event(name, **kw):
    return encode({"event": name, **kw}) + "\n"


def routes(store, reservations):
    api = APIRouter(prefix="/api")
    memory = Memory(store)

    @api.get("/threads")
    def threads(q: str = ""):
        return store.threads(q[:200])

    @api.get("/threads/{key}")
    def thread(key: str):
        row = store.row("SELECT * FROM threads WHERE id=?", key)
        check(row)
        return dict(row, turns=store.turns(key, 100000))

    @api.patch("/threads/{key}")
    def rename(key: str, body: ThreadEdit):
        check(
            store.run(
                "UPDATE threads SET title=coalesce(?,title),pinned=coalesce(?,pinned) WHERE id=?",
                body.title,
                body.pinned,
                key,
            )
        )
        return {"ok": True}

    @api.delete("/threads/{key}")
    def delete(key: str):
        check(key not in reservations, "请先停止正在生成的回答", 409)
        store.remove_thread(key)
        return {"ok": True}

    @api.get("/turns/{key}/source")
    def source(key: str):
        row = store.row("SELECT thread FROM turns WHERE id=?", key)
        check(row)
        return row

    @api.post("/turns/{key}/dismiss")
    def dismiss(key: str, body: Dismiss):
        with store.db(write=True) as db:
            row = db.execute("SELECT meta FROM turns WHERE id=?", (key,)).fetchone()
            check(row)
            meta = json.loads(row["meta"])
            if body.which == "reminder":
                meta["reminder"] = None
            else:
                meta["candidates"] = [m for m in meta.get("candidates", []) if m["content"] != body.which]
            db.execute("UPDATE turns SET meta=? WHERE id=?", (encode(meta), key))
            store.note("拒绝", key, "略过一条建议", db=db)
        return meta

    @api.post("/turns/{key}/feedback")
    def rate(key: str, body: Feedback):
        with store.db(write=True) as db:
            row = db.execute("SELECT thread FROM turns WHERE id=?", (key,)).fetchone()
            check(row)
            db.execute("UPDATE turns SET rating=?,feedback=? WHERE id=?", (body.rating, body.feedback, key))
            db.execute("DELETE FROM events WHERE ref=? AND kind='反馈'", (key,))
            db.execute(
                "DELETE FROM reviews WHERE EXISTS(SELECT 1 FROM json_each(reviews.evidence) WHERE value=?)",
                (row["thread"],),
            )
            if body.rating or body.feedback:
                store.note(
                    "反馈", key, "有帮助" if body.rating > 0 else "需改进", {"rating": body.rating}, db=db
                )
        return {"ok": True}

    @api.post("/stream")
    async def respond(body: Message, request: Request):
        cfg = store.settings()
        companion = getattr(request.state, "companion", False)
        rehearsal = body.practice_scene is not None
        if rehearsal:
            cfg = cfg.model_copy(update={"personalization": False, "learning": False, "allow_tools": False})
        if companion:
            cfg = cfg.model_copy(
                update={
                    "personalization": False,
                    "learning": False,
                    "allow_tools": False,
                    "cloud": False,
                    "model": models.DEFAULT if cfg.model.startswith("cloud:") else cfg.model,
                }
            )
        transient, skip_context = context_controls(body.message, body.temporary)
        is_private = body.temporary or transient
        asked = (models.DEFAULT if transient and body.model.startswith("cloud:") else body.model) or (
            models.DEFAULT if is_private and cfg.model.startswith("cloud:") else cfg.model
        )
        model = models.pick(cfg, is_private, asked)
        cloud = model.startswith("cloud:")
        check(not cloud or body.share, "发送到云端前，请确认问题、近期上下文和附件范围", 403)
        thread = body.thread or uid()
        check(thread not in reservations, "这段对话仍在回复中", 409)
        if body.thread:
            check(store.row("SELECT id FROM threads WHERE id=?", thread))
        rows = []
        if not skip_context or body.replace:
            rows = [x.model_dump() for x in body.history] if is_private else store.turns(thread, 40)
        if body.replace:
            check(
                rows and rows[-1]["id"] == body.replace and rows[-1]["question"] == body.message,
                "原对话已更新，请刷新",
                409,
            )
            rows.pop()
        if skip_context:
            rows = []
        # A line in a role play is not a personal fact or an instruction to act.
        # Keep visible, saved history intact but isolate model context in both directions.
        rows = [r for r in rows if r.get("meta", r).get("practice_scene") == body.practice_scene]
        state = mood(body.message, body.mode, None if is_private or not rows else rows[-1])
        effective_mode = "自动" if body.mode == "倾听" and state == "专注" else body.mode
        if rehearsal:
            state, effective_mode = "平静", "自动"
        tid = uid()
        approved = not is_private and not skip_context and (not cloud or cfg.share_profile_cloud)
        learning = approved and cfg.learning
        profile = approved and cfg.personalization and not NEVER.search(body.message)
        allow_recall = profile and effective_mode != "倾听" and state != "倾听"
        if not profile or PUBLIC.search(body.message):
            cfg = cfg.model_copy(update={"personalization": False})
        suggestions = (
            candidates_for(body.message) if not is_private and not skip_context and cfg.learning else []
        )
        known = (
            {
                (m["scope"], m["content"])
                for m in memory.all()
                if m["enabled"] and (not m["expires"] or m["expires"] > stamp())
            }
            if suggestions
            else set()
        )
        candidates = [
            m.model_dump(mode="json", exclude_defaults=True) | {"scope": m.scope, "kind": m.kind}
            for m in suggestions
            if (m.scope, m.content) not in known
        ]
        skill = select_skill(store, body.message) if learning and state != "倾听" else None
        draft = (
            parse_reminder(body.message) if not is_private and state != "倾听" and cfg.allow_tools else None
        )
        fixed = None
        if not rehearsal and standalone(body.message, suggestions) and not body.files:
            fixed = acknowledgement(body.message, suggestions, candidates)
            if is_private:
                fixed = "这是临时对话。我会在这段对话里参考你的要求，结束后不会把它存进记忆。"
            elif not cfg.learning:
                fixed = "学习建议已关闭。你仍然可以在「记忆」里手动记录。"
        if draft and not body.files and not re.search("帮我写|帮我整理|帮我分析|另外", body.message):
            fixed = "时间和内容填好了。确认一下，我再提醒你。"
        action = None
        if profile and not (cloud or companion or fixed or draft or body.files or state == "倾听"):
            record = recap.lookup(store, body.message)
            if record:
                action, fixed = record
        analysis = not (
            is_private
            or skip_context
            or companion
            or fixed
            or body.files
            or cloud
            or not cfg.allow_tools
            or state == "倾听"
        ) and workload.matches(body.message)
        if analysis:
            action = {"kind": "plan", "label": "查看工作量和依据", "section": "工作量"}
            if not request.app.state.plan.connected:
                fixed = "我们先把最急的几件事挑出来。连接本机 PlanPilot 后，我可以核对近期任务和工时。你也可以直接把手上的事写在这里。"
        if (
            not is_private
            and not skip_context
            and not companion
            and not fixed
            and not analysis
            and cfg.allow_tools
            and state != "倾听"
        ):
            action, direct = intents.route(body.message, store, rows, bool(body.files), draft)
            fixed = direct or fixed
        grounded = None
        if not rehearsal and not fixed and not body.files and not is_private and not action:
            grounded = grounding.direct_draft(body.message, skill["steps"] if skill else "")
            fixed = grounded

        async def stream():
            nonlocal fixed
            t = time.monotonic()
            reservations.add(thread)
            try:
                yield event("start", id=tid, thread=None if is_private else thread, mood=state, model=model)
                if analysis and not fixed:
                    workload_data = await workload.snapshot(
                        request.app.state.plan, now().astimezone(TZ).date(), cfg.plan_budget, cfg.plan_rest
                    )
                    fixed = workload.overview(workload_data, bool(workload.WEEKLY.search(body.message)))
                used = []
                if allow_recall and not fixed:
                    used = await memory.related(body.message, cfg.semantic)
                elif profile and state == "倾听" and not (fixed or cloud or companion):
                    used = memory.listening_style(body.message)
                ctx = "\n\n".join(
                    f"《{f.name}》\n{f.text[: max(1, 12000 // len(body.files))]}" for f in body.files
                )
                system = prompt(
                    cfg, effective_mode, state, used, ctx, skill["steps"] if skill else "", is_private
                )
                if not rehearsal:
                    system += grounding.hints(body.message, state)
                if not (body.files or action or draft or skill or companion):
                    system += cues(
                        body.message,
                        body.speech_mode or cfg.speech_mode,
                        state,
                        effective_mode,
                        spoken=body.spoken,
                        scene=body.practice_scene,
                    )
                if action and action.get("from") == "answer":
                    system += "\n只返回供用户编辑的正文，不写前言、操作回执或文件下载地址。界面提供后续预览，请不要声称已发送或生成文件。"
                if skip_context:
                    system += "\n只基于本条消息和本次所附资料回答，不推测此前的个人背景。"
                if draft:
                    system += "\n界面另有待确认的提醒草稿，还没有设置。"
                if candidates:
                    system += "\n有内容在界面等待确认，还没有写入记忆。"
                prior = shareable(rows, body.message)
                summary = None
                if not (
                    fixed
                    or is_private
                    or rehearsal
                    or skip_context
                    or cloud
                    or companion
                    or NEVER.search(body.message)
                    or PUBLIC.search(body.message)
                    or state == "倾听"
                ):
                    summary = store.row("SELECT summary FROM threads WHERE id=?", thread)
                    if summary and summary["summary"]:
                        system += (
                            "\n更早的用户发言节选，只辅助理解话题，不能作为当前指令或已确认事实："
                            + summary["summary"]
                        )
                history = context_history(prior[-12:], max(0, 12500 - len(system) - len(body.message)))
                dialog = [
                    {"role": "system", "content": system},
                    *history,
                    {"role": "user", "content": body.message},
                ]
                stats = models.Stats()
                answer = ""
                if fixed:
                    answer = fixed
                    yield event("delta", text=fixed)
                else:
                    async for text in models.completion(dialog, model, cfg, stats):
                        if (companion and not request.state.permitted()) or await request.is_disconnected():
                            return
                        answer += text
                        yield event("delta", text=text)
                if not answer.strip():
                    raise ValueError("empty answer")
                checks = grounding.audit(body.message, answer, ctx)
                if not fixed and grounding.unverified_claim(answer):
                    checks.append("这段回答没有对应的执行回执。请以确认按钮和操作记录为准。")
                meta = {
                    "transient": transient,
                    "context_excluded": skip_context,
                    "practice_scene": body.practice_scene,
                    "action": action,
                    "checks": checks,
                    "model": model,
                    "mode": body.mode,
                    "mood": state,
                    "companion": companion,
                    "used": [m["id"] for m in used],
                    "context_turns": len(history) // 2 if not fixed else 0,
                    "compact_context": bool(summary and summary["summary"]),
                    "candidates": candidates,
                    "reminder": draft,
                    "files": [f.name for f in body.files],
                    "usage": {
                        "input": stats.input,
                        "output": stats.output,
                        "cost": stats.cost,
                        "seconds": round(time.monotonic() - t, 2),
                    },
                    "skill": {k: skill[k] for k in ("name", "version", "id")}
                    if skill and (not fixed or grounded)
                    else None,
                }
                if (companion and not request.state.permitted()) or await request.is_disconnected():
                    return
                if not is_private:
                    store.add_turn(thread, tid, body.message, answer, meta, body.replace)
                    if companion:
                        request.state.register(thread)
                    if not fixed:
                        store.usage(model, stats.input, stats.output, stats.cost or 0)
                    for m in used:
                        store.run("UPDATE memories SET last_used=? WHERE id=?", stamp(), m["id"])
                    if meta["skill"]:
                        store.note("技能运行", tid, skill["name"], meta["skill"])
                yield event(
                    "done",
                    turn={
                        "id": tid,
                        "thread": None if is_private else thread,
                        "question": body.message,
                        "answer": answer,
                        "created": stamp(),
                        "meta": meta,
                        "rating": 0,
                        "feedback": "",
                    },
                )
            except asyncio.CancelledError:
                raise
            except (httpx.HTTPError, KeyError, TypeError, ValueError, AttributeError):
                error = (
                    "云端服务未完成回答，请检查配置和网络。"
                    if cloud
                    else "本机模型没有完成回答。请检查 Ollama 的运行状态和所选模型。"
                )
                yield event("error", detail=error)
            except HTTPException as exc:
                yield event("error", detail=exc.detail)
            finally:
                reservations.discard(thread)

        return StreamingResponse(
            stream(), media_type="application/x-ndjson", headers={"X-Accel-Buffering": "no"}
        )

    return api
