"""Local time, recurrence and delivery. Only the Mac process dispatches notices."""

from __future__ import annotations

import calendar
import hashlib
import re
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter
from pydantic import Field, field_validator
from tzlocal import get_localzone

from .store import Store, Strict, check, now, stamp, uid

TZ = get_localzone()
Period = Literal["一次", "每天", "工作日", "每周", "每月", "每年"]
Kind = Literal["提醒", "关心", "晨间梳理", "每周回顾", "记忆复核", "目标检查"]
OPTIONS = {
    "目标": "nudge_goals",
    "回顾": "nudge_reflection",
    "记忆": "nudge_memories",
    "决定": "nudge_decisions",
}


class Reminder(Strict):
    title: str = Field(min_length=1, max_length=240)
    due: datetime
    period: Period = "一次"
    kind: Kind = "提醒"
    origin: str = Field("", pattern="^([a-f0-9]{32})?$")

    @field_validator("due")
    @classmethod
    def tz(cls, v):
        if not v.tzinfo:
            raise ValueError("请指定时区")
        return v


class Goal(Strict):
    title: str = Field(min_length=1, max_length=120)
    area: Literal["生活", "工作", "健康", "学习", "关系", "财务", "创作", "其他"] = "生活"
    description: str = Field("", max_length=1500)
    due: date | None = None
    progress: int = Field(0, ge=0, le=100)


class Snooze(Strict):
    minutes: int = Field(10, ge=1, le=10080)


def cn_num(value):
    if value.isdigit():
        return int(value)
    value = value.replace("两", "二").replace("〇", "零")
    digits = "零一二三四五六七八九"
    if "十" in value:
        a, b = value.split("十", 1)
        return (digits.index(a) if a else 1) * 10 + (digits.index(b) if b else 0)
    return int("".join(str(digits.index(c)) for c in value))


def parse_reminder(message, at=None):
    """Recognize an explicit request with a time. Ambiguities remain editable drafts."""
    at = (at or now()).astimezone(TZ)
    if re.search(
        r"别提醒|不要提醒|不必提醒|不用提醒|取消提醒|不再提醒|只是举例|「|“|\?|？|翻译|假如", message
    ):
        return None
    fragment = next(
        (
            s.strip()
            for s in re.split(r"[。；！\n]", message)
            if re.search(r"提醒我|叫我|喊我|提醒一下我", s)
        ),
        None,
    )
    if not fragment:
        return None
    period = next((p for p in ("工作日", "每天", "每周", "每月", "每年") if p in fragment), "一次")
    nums = "[零〇一二三四五六七八九十两0-9]{1,3}"
    offset = re.search(f"({nums})(分钟|小时|天)(?:以|之)?后", fragment)
    time = re.search(f"({nums})(?:[点時时:：])(?:(半)|({nums})分?)?", fragment)
    title = re.split("提醒一下我|提醒我|叫我|喊我", fragment, maxsplit=1)[-1]
    try:
        if offset:
            value = cn_num(offset[1])
            if value < 1:
                return None
            target = (
                at + timedelta(minutes=value * {"分钟": 1, "小时": 60, "天": 1440}[offset[2]])
            ).replace(microsecond=0)
            title = title.replace(offset[0], "", 1)
        elif time:
            h = cn_num(time[1])
            m = 30 if time[2] else cn_num(time[3]) if time[3] else 0
            if 0 < h < 12 and re.search(r"下午|晚上|今晚|明晚|傍晚|夜里|午后", fragment):
                h += 12
            if h == 12 and "凌晨" in fragment:
                h = 0
            plus = 2 if "后天" in fragment else 1 if re.search(r"明天|明早|明晚|明日", fragment) else 0
            target = at.replace(hour=h, minute=m, second=0, microsecond=0) + timedelta(days=plus)
            weekday = re.search(r"(下周|周|星期)([一二三四五六日天])", fragment)
            exact = re.search(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})[日号]", fragment)
            if exact:
                target = target.replace(
                    year=int(exact[1] or at.year), month=int(exact[2]), day=int(exact[3])
                )
                if target <= at and not exact[1]:
                    target = target.replace(year=target.year + 1)
            elif weekday:
                delta = "一二三四五六日".index(weekday[2].replace("天", "日")) - at.weekday()
                if weekday[1] == "下周" or delta < 0 or (not delta and target <= at):
                    delta += 7
                target += timedelta(days=delta)
            elif target <= at:
                if "今天" in fragment:
                    return None
                target += timedelta(days=1)
            if period == "工作日":
                while target.weekday() >= 5:
                    target += timedelta(days=1)
            title = title.replace(time[0], "", 1)
            if exact:
                title = title.replace(exact[0], "", 1)
            title = re.sub(
                r"^(?:在|明天|明早|明晚|后天|今天|今晚|每天|每周|每月|早上|上午|下午|晚上|周[一二三四五六日天]|下周[一二三四五六日天])+",
                "",
                title,
            )
        else:
            return None
        title = re.split("[，,](?:别|不|不用|之后|结束|但|另外)", title.strip(" ，,：:")).pop(0).strip()
        if not title or target <= at:
            return None
        return Reminder(title=title, due=target, period=period).model_dump(mode="json")
    except (ValueError, OverflowError):
        return None


def next_due(due, period, anchor, at):
    if period == "一次":
        return None
    dt = datetime.fromisoformat(due).astimezone(TZ)
    local = at.astimezone(TZ)
    if period in ("每天", "工作日", "每周"):
        jump = 7 if period == "每周" else 1
        n = max(0, (local.date() - dt.date()).days // jump)
        dt += timedelta(days=n * jump)
        if dt <= local:
            dt += timedelta(days=jump)
        while period == "工作日" and dt.weekday() >= 5:
            dt += timedelta(days=1)
    else:
        while dt <= local:
            year = dt.year + int(dt.month == 12 or period == "每年")
            month = dt.month if period == "每年" else dt.month % 12 + 1
            dt = dt.replace(
                year=year, month=month, day=min(anchor or dt.day, calendar.monthrange(year, month)[1])
            )
    return stamp(dt)


def schedule(store, reminder, ref=None):
    check(reminder.due > now() - timedelta(seconds=4), "提醒时间已过，请重新选择", 422)
    title = reminder.title
    due = stamp(reminder.due)
    fingerprint = hashlib.sha256(f"{title.lower().strip()}|{due[:16]}|{reminder.kind}".encode()).hexdigest()
    key = ref or uid()
    with store.db(write=True) as db:
        existing = db.execute("SELECT id FROM reminders WHERE fingerprint=?", (fingerprint,)).fetchone()
        if reminder.origin:
            ref_id = existing["id"] if existing else key
            check(
                db.execute(
                    """UPDATE turns SET meta=json_set(json_remove(meta,'$.reminder'),'$.reminder_id',?) WHERE id=?""",
                    (ref_id, reminder.origin),
                ).rowcount,
                "原对话已经删除",
                409,
            )
        if existing:
            return {"id": existing["id"], "duplicate": True}
        db.execute(
            "INSERT INTO reminders(id,title,due,period,kind,created,repeat_anchor,fingerprint) VALUES(?,?,?,?,?,?,?,?)",
            (
                key,
                title,
                due,
                reminder.period,
                reminder.kind,
                stamp(),
                reminder.due.astimezone(TZ).day,
                fingerprint,
            ),
        )
        store.note("日程", key, "设定" + reminder.kind, db=db)
    return {"id": key, "duplicate": False}


def routine(db, kind, at):
    """No model call, no external data and no unsolicited tool use."""
    local = at.astimezone(TZ)
    start = stamp(local.replace(hour=0, minute=0, second=0, microsecond=0))
    end = stamp(local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1))
    if kind == "晨间梳理":
        n = db.execute(
            "SELECT COUNT(*) FROM reminders WHERE kind='提醒' AND state='active' AND due>=? AND due<?",
            (start, end),
        ).fetchone()[0]
        g = db.execute("SELECT COUNT(*) FROM goals WHERE progress<100").fetchone()[0]
        return f"今天还有 {n} 件事待提醒，{g} 个目标在进行。先选一件最重要的，好吗？"
    if kind == "每周回顾":
        count = db.execute(
            "SELECT COUNT(*) FROM turns WHERE created>=? AND created<=?",
            (stamp(at - timedelta(days=7)), stamp(at)),
        ).fetchone()[0]
        return (
            f"过去 7 天聊过 {count} 轮。可以去「成长」生成这周的回顾。"
            if count
            else "过去 7 天没有保存的对话。有想留给下周的想法吗？"
        )
    if kind == "记忆复核":
        n = db.execute(
            "SELECT COUNT(*) FROM memories WHERE enabled AND expires IS NOT NULL AND expires<?",
            (stamp(at + timedelta(days=7)),),
        ).fetchone()[0]
        return f"有 {n} 条记忆已过期或将在一周内过期。可以看看哪些还需要保留。"
    if kind == "目标检查":
        g = db.execute("SELECT COUNT(*) FROM goals WHERE progress<100").fetchone()[0]
        return (
            f"手上还有 {g} 个进行中的目标。要不要挑一个更新进度？"
            if g
            else "现在没有进行中的目标，有想开始的新计划吗？"
        )
    return "按你的安排来提醒你" if kind == "提醒" else "到了你想聊聊的时间"


def quiet(cfg, at):
    t = at.astimezone(TZ).strftime("%H:%M")
    a, b = cfg.quiet_start, cfg.quiet_end
    return bool(
        (cfg.focus_until and datetime.fromisoformat(cfg.focus_until) > at)
        or (a <= t < b if a <= b else t >= a or t < b)
    )


def tick(store: Store, at=None, meeting=False):
    at = at or now()
    cfg = store.settings()
    local = at.astimezone(TZ)
    today = local.date().isoformat()
    start = stamp(local.replace(hour=0, minute=0, second=0, microsecond=0))
    allow = cfg.proactive and not meeting and not quiet(cfg, at)
    delivered = []
    with store.db(write=True) as db:
        quota = (
            cfg.daily_limit
            - db.execute(
                "SELECT COUNT(*) FROM notices WHERE created>=? AND kind!='提醒'", (start,)
            ).fetchone()[0]
        )

        def put(kind, title, detail, source):
            nonlocal quota
            if kind != "提醒" and (not allow or quota <= 0):
                return False
            key = uid()
            n = db.execute(
                "INSERT OR IGNORE INTO notices(id,kind,title,detail,created,source) VALUES(?,?,?,?,?,?)",
                (key, kind, title, detail, stamp(at), source),
            ).rowcount
            if n:
                delivered.append(key)
                if kind != "提醒":
                    quota -= 1
            return True

        for r in db.execute(
            "SELECT * FROM reminders WHERE state='active' AND due<=? ORDER BY kind!='提醒',due",
            (stamp(at),),
        ).fetchall():
            source = f"r:{r['id']}:{r['due']}"
            if not put(r["kind"], r["title"], routine(db, r["kind"], at), source):
                continue
            due = next_due(r["due"], r["period"], r["repeat_anchor"], at)
            fp = (
                hashlib.sha256(f"{r['title'].lower().strip()}|{due[:16]}|{r['kind']}".encode()).hexdigest()
                if due
                else None
            )
            if (
                fp
                and db.execute(
                    "SELECT 1 FROM reminders WHERE fingerprint=? AND id!=?", (fp, r["id"])
                ).fetchone()
            ):
                due = fp = None
            db.execute(
                "UPDATE reminders SET due=?,state=?,fingerprint=? WHERE id=?",
                (due or r["due"], "active" if due else "done", fp, r["id"]),
            )
        if allow and quota > 0 and local.hour >= 9:
            for g in (
                db.execute(
                    "SELECT * FROM goals WHERE progress<100 AND due>=? AND due<=? ORDER BY due",
                    (today, (local.date() + timedelta(days=1)).isoformat()),
                ).fetchall()
                if cfg.nudge_goals
                else []
            ):
                put(
                    "目标",
                    g["title"],
                    "目标今天到期，要调整一下节奏吗？"
                    if g["due"] == today
                    else "明天是目标日期，还有什么想一起梳理的？",
                    f"g:{g['id']}:{g['due']}",
                )
            if cfg.nudge_decisions and cfg.personalization and local.hour >= 12:
                yesterday = (local.date() - timedelta(days=1)).isoformat()
                if db.execute(
                    "SELECT 1 FROM memories WHERE enabled AND occurred=? AND kind IN ('决定','约定') AND (expires IS NULL OR expires>?) LIMIT 1",
                    (yesterday, stamp(at)),
                ).fetchone():
                    put("决定", "昨天留下的那件事", "想接着聊聊昨天的决定或约定吗？", f"decision:{today}")
            if cfg.nudge_memories and cfg.personalization and local.hour >= 10:
                until = stamp(at + timedelta(days=3))
                if db.execute(
                    "SELECT 1 FROM memories WHERE enabled AND expires>? AND expires<=? LIMIT 1",
                    (stamp(at), until),
                ).fetchone():
                    put(
                        "记忆",
                        "有记忆即将到期",
                        "可以看看还有哪些内容适合继续保留。",
                        f"expires:{local:%G-%V}",
                    )
            if local.hour >= 18 and quota and cfg.learning and cfg.nudge_reflection:
                count = db.execute("SELECT COUNT(*) FROM turns WHERE created>=?", (start,)).fetchone()[0]
                if count >= 4:
                    put("回顾", "今天聊了不少", "想一起挑一件值得记住的小事吗？", f"reflection:{today}")
    return delivered


def routes(store):
    api = APIRouter(prefix="/api")

    @api.get("/today")
    def today():
        return {
            "reminders": store.rows("SELECT * FROM reminders ORDER BY state,due"),
            "goals": store.rows("SELECT * FROM goals ORDER BY progress=100,updated DESC"),
            "notices": store.rows("SELECT * FROM notices WHERE read<2 ORDER BY created DESC LIMIT 100"),
            "timezone": str(TZ),
            "now": stamp(),
        }

    @api.post("/reminders")
    def create(body: Reminder):
        return schedule(store, body)

    @api.delete("/reminders/{key}")
    def cancel(key: str):
        with store.db(write=True) as db:
            check(db.execute("DELETE FROM reminders WHERE id=?", (key,)).rowcount)
            db.execute("DELETE FROM notices WHERE instr(source,?)=1", (f"r:{key}:",))
            store.note("撤销", key, "已移除提醒", db=db)
        return {"ok": True}

    @api.post("/reminders/{key}/toggle")
    def toggle(key: str):
        with store.db(write=True) as db:
            row = db.execute(
                "SELECT * FROM reminders WHERE id=? AND state IN ('active','paused')", (key,)
            ).fetchone()
            check(row, "这条提醒已结束", 409)
            due = row["due"]
            state = "paused" if row["state"] == "active" else "active"
            if state == "active" and due <= stamp():
                due = next_due(due, row["period"], row["repeat_anchor"], now())
                check(due, "这条一次性提醒已过期，请重新安排", 409)
            fp = hashlib.sha256(
                f"{row['title'].lower().strip()}|{due[:16]}|{row['kind']}".encode()
            ).hexdigest()
            check(
                not db.execute(
                    "SELECT 1 FROM reminders WHERE fingerprint=? AND id!=?", (fp, key)
                ).fetchone(),
                "同一时间已有相同提醒",
                409,
            )
            db.execute("UPDATE reminders SET state=?,due=?,fingerprint=? WHERE id=?", (state, due, fp, key))
            store.note("日程", key, "已暂停提醒" if state == "paused" else "已恢复提醒", db=db)
        return {"state": state, "due": due}

    @api.post("/notices/{key}/snooze")
    def snooze(key: str, body: Snooze):
        r = store.row("SELECT * FROM notices WHERE id=? AND read<2", key)
        check(r)
        info = schedule(store, Reminder(title=r["title"], due=now() + timedelta(minutes=body.minutes)))
        store.run("UPDATE notices SET read=2 WHERE id=?", key)
        return info

    @api.post("/notices/{key}/read")
    def read(key: str):
        check(store.run("UPDATE notices SET read=1 WHERE id=? AND read=0", key), "这条消息已读", 409)
        return {"ok": True}

    @api.post("/notices/{key}/mute")
    def mute(key: str):
        r = store.row("SELECT kind FROM notices WHERE id=? AND read<2", key)
        check(r and r["kind"] in OPTIONS, "这条消息需要在提醒列表里暂停或取消", 409)
        flag = OPTIONS[r["kind"]]
        cfg = store.settings()
        store.configure(cfg.model_copy(update={flag: False}))
        store.run("UPDATE notices SET read=2,title='',detail='' WHERE id=?", key)
        store.note("拒绝", key, "不再主动推送" + r["kind"] + "消息")
        return {"ok": True}

    @api.delete("/notices/{key}")
    def dismiss(key: str):
        check(store.run("UPDATE notices SET read=2,title='',detail='' WHERE id=?", key))
        return {"ok": True}

    @api.post("/goals")
    def create_goal(body: Goal):
        return put_goal(uid(), body, create=True)

    @api.put("/goals/{key}")
    def put_goal(key: str, body: Goal, create: bool = False):
        t = stamp()
        with store.db(write=True) as db:
            old = db.execute("SELECT * FROM goals WHERE id=?", (key,)).fetchone()
            check(old or create)
            if old and (
                str(body.due or "") != old["due"] or old["title"] != body.title or body.progress == 100
            ):
                db.execute("DELETE FROM notices WHERE instr(source,?)=1", (f"g:{key}:",))
            db.execute(
                "INSERT OR REPLACE INTO goals VALUES(?,?,?,?,?,?,?,?)",
                (
                    key,
                    body.title,
                    body.area,
                    body.description,
                    str(body.due or ""),
                    body.progress,
                    old["created"] if old else t,
                    t,
                ),
            )
            store.note(
                "完成" if body.progress == 100 else "目标",
                key,
                "目标进度更新到 " + str(body.progress) + "%",
                {"progress": body.progress},
                db=db,
            )
        return {"id": key}

    @api.delete("/goals/{key}")
    def remove_goal(key: str):
        with store.db(write=True) as db:
            check(db.execute("DELETE FROM goals WHERE id=?", (key,)).rowcount)
            db.execute("DELETE FROM notices WHERE instr(source,?)=1", (f"g:{key}:",))
            db.execute("DELETE FROM events WHERE ref=?", (key,))
            db.execute(
                "DELETE FROM reviews WHERE EXISTS(SELECT 1 FROM json_each(reviews.evidence) WHERE value=?)",
                (f"g:{key}",),
            )
        return {"ok": True}

    return api
