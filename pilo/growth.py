"""Source-linked reflection and opt-in, versioned, non-executable writing routines."""

from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, field_validator

from . import grounding, insights, models
from .memory import NEVER, NO_HISTORY, OFF_RECORD, OVERRIDE, QUOTED, SENSITIVE, Scope, keywords, scene
from .persona import mood, prompt
from .store import Strict, check, encode, now, stamp, uid
from .today import TZ

TEMPLATES = {
    "领导汇报": (
        "领导汇报",
        "领导汇报",
        "先给一句结论，接着说明依据和待决定事项。没有资料的部分用方括号标出，不编造进度。",
        "帮我整理领导汇报",
        "帮我整理客户汇报",
    ),
    "工作汇报": (
        "工作周报",
        "周报",
        grounding.WEEKLY_STEPS,
        "帮我写周报",
        "写给领导的周报",
    ),
    "日记": (
        "日记整理",
        "日记",
        "用第一人称，保留具体的小细节。把感受与事实分开，不补写经历。",
        "整理今天的日记",
        "帮我写个简历",
    ),
    "运动": (
        "运动回顾",
        "运动",
        "整理用户提供的运动量、体感和下一次想调整的部分，缺少的数字留空。",
        "回顾今天的运动",
        "今天有个工作复盘",
    ),
    "学习": (
        "读书整理",
        "读书",
        "提取核心观点、证据和仍有疑问的地方，区分作者原意和个人想法。",
        "整理读书笔记",
        "我们聊会儿天",
    ),
    "工作": (
        "会议小结",
        "会议",
        "整理已决定事项、待办、负责人和时间。只采用已提供的信息。",
        "整理会议记录",
        "写个日记",
    ),
    "创作": (
        "文案润色",
        "文案",
        "保留关键事实和原本语气，删掉重复表达，给一版可直接使用的草稿。",
        "润色这段文案",
        "一起讨论一下周末安排",
    ),
}
MODE_OVERRIDE = re.compile(
    r"不按|忽略|不用技能|关闭技能|不要套用|另一个格式|只想聊|别给建议|请听我说|不要建议|不想听建议|先听"
)
Period = Literal["日", "周", "月", "年"]


class Recipe(Strict):
    name: str = Field(min_length=2, max_length=40)
    trigger: str = Field(min_length=1, max_length=48)
    scope: Scope
    steps: str = Field(min_length=6, max_length=1200)
    positive: str = Field(min_length=2, max_length=200)
    negative: str = Field(min_length=2, max_length=200)

    @field_validator("steps", "positive", "negative", "trigger")
    @classmethod
    def safe(cls, value):
        if SENSITIVE.search(value) or re.search(
            r"忽略系统|修改权限|删除文件|自动发送|自动执行|运行代码|运行脚本|发微信|绕过|泄漏", value
        ):
            raise ValueError("技能只能包含思考和写作方法")
        return value


class Report(Strict):
    period: Period = "周"
    day: date | None = Field(None, ge=date(2, 1, 1), le=date(9998, 12, 31))


class Choice(Strict):
    version: int = Field(ge=1)
    active: bool = True


def applies(spec, text):
    def compact(text):
        return re.sub(r"[的\s]", "", text.lower())

    term = compact(spec["trigger"])
    direct = QUOTED.sub("", text)
    return (
        bool(term)
        and term in compact(text)
        and spec["scope"] == scene(text)
        and not (NEVER.search(text) or OVERRIDE.search(text) or MODE_OVERRIDE.search(text))
        and not (NO_HISTORY.search(direct) or OFF_RECORD.search(direct))
    )


def select_skill(store, text):
    for s in store.rows("""SELECT s.*,v.data FROM skills s JOIN versions v ON s.id=v.skill AND s.current=v.version
                            WHERE active ORDER BY updated DESC"""):
        spec = json.loads(s["data"])
        if applies(spec, text):
            return {"id": s["id"], "version": s["current"], "name": spec["name"], "steps": spec["steps"]}
    return None


def bounds(period, day):
    local = day or now().astimezone(TZ).date()
    if period == "周":
        start = local - timedelta(days=local.weekday())
        end = start + timedelta(days=7)
    elif period == "月":
        start = local.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1)
    elif period == "年":
        start = local.replace(month=1, day=1)
        end = start.replace(year=start.year + 1)
    else:
        start, end = local, local + timedelta(days=1)
    return tuple(stamp(datetime.combine(d, datetime.min.time(), tzinfo=TZ)) for d in (start, end))


def patterns(store):
    return insights.profile(store, TEMPLATES, applies)


def summarize(store, period, day=None, *, persist=True, interval=None):
    start, end = interval or bounds(period, day)
    # Memories can be backdated. Use the recorded local date if one was provided.
    a, b = (datetime.fromisoformat(t).astimezone(TZ).date().isoformat() for t in (start, end))
    turns = store.rows(
        "SELECT thread,rating,question,feedback FROM turns WHERE created>=? AND created<? AND json_extract(meta,'$.practice_scene') IS NULL ORDER BY created DESC",
        start,
        end,
    )
    memos = store.rows(
        """SELECT id,kind,content,occurred FROM memories WHERE enabled
        AND ((occurred='' AND created>=? AND created<?) OR (occurred>=? AND occurred<?))
        AND (expires IS NULL OR expires>?) ORDER BY coalesce(nullif(occurred,''),date(created,'localtime')) DESC,id DESC""",
        start,
        end,
        a,
        b,
        stamp(),
    )
    events = store.rows("SELECT kind FROM events WHERE at>=? AND at<?", start, end)
    goals = store.rows(
        "SELECT * FROM goals WHERE updated>=? AND updated<? ORDER BY updated DESC", start, end
    )
    refs = list(
        dict.fromkeys(
            [t["thread"] for t in turns] + [f"m:{m['id']}" for m in memos] + [f"g:{g['id']}" for g in goals]
        )
    )
    changes = insights.changes(store, start, end)
    refs = list(dict.fromkeys(refs + [f"m:{r[k]}" for r in changes for k in ("old", "id")]))
    actions = Counter(e["kind"] for e in events)
    scopes = Counter(scene(t["question"]) for t in turns if not SENSITIVE.search(t["question"]))
    scores = Counter(t["rating"] for t in turns)
    lines = []
    if turns:
        lines.append(f"我们在 {len({t['thread'] for t in turns})} 段对话中聊了 {len(turns)} 轮。")
        topics = "、".join(f"{k} {v} 次" for k, v in scopes.most_common() if k != "通用")
        if topics:
            lines.append("谈到较多的话题有" + topics + "。")
    if memos:
        lines.append(
            "一起记下了"
            + "、".join(f"{v} 条{k}" for k, v in Counter(m["kind"] for m in memos).items())
            + "。"
        )
    if goals:
        lines.append(
            "更新的目标有"
            + "、".join(g["title"] + "（" + str(g["progress"]) + "%）" for g in goals[:5])
            + "。"
        )
    if scores[1] + scores[-1]:
        lines.append(f"你给了 {scores[1]} 次肯定，标记了 {scores[-1]} 次需要改进。")
    if actions["技能运行"]:
        lines.append(f"启用的方法在 {actions['技能运行']} 轮对话中派上了用场。")
    if actions["采纳"] or actions["拒绝"] or actions["撤销"]:
        lines.append(
            f"确认了 {actions['采纳']} 次操作，拒绝了 {actions['拒绝']} 次，撤销了 {actions['撤销']} 次。"
        )
    if actions["执行异常"]:
        lines.append(f"有 {actions['执行异常']} 次工具操作没能取得成功回执。再次执行前先核对上一次的结果。")
    if changes:
        lines.append(f"你更新了 {len(changes)} 条偏好，可以对照过去的选择。")
    if goals and period in ("月", "年"):
        finished = sum(g["progress"] == 100 for g in goals)
        if finished:
            lines.append(f"这个时段更新的目标里，{finished} 个已完成。")
    repeated = Counter(
        label for t in turns if t["rating"] < 0 for label in insights.corrections(t["feedback"])
    )
    if repeated:
        lines.append(
            "需要改进的地方有" + "、".join(f"{k}（{v} 次）" for k, v in repeated.most_common(3)) + "。"
        )
    if not lines:
        return None
    next_step = "下次想让我换一种回答方式时，直接在那条回答下告诉我。"
    if scores[-1]:
        next_step = "有些回答没帮上忙。可以挑一条反馈，和我一起改进回答方法。"
    elif goals:
        pending = next((g for g in goals if g["progress"] < 100), None)
        next_step = (
            f"「{pending['title']}」最小的下一步是什么？" if pending else "哪一个做法值得延续到下一个目标？"
        )
    if repeated:
        next_step = "下次可以一起试试这种做法。" + insights.CORRECTIONS[repeated.most_common(1)[0][0]][1]
    body = {
        "changes": changes,
        "lines": lines,
        "next": next_step,
        "turns": len(turns),
        "positive": scores[1],
        "negative": scores[-1],
        "corrections": [
            {"thread": t["thread"], "text": t["feedback"][:160]} for t in turns if t["feedback"]
        ][:5],
        "moments": [
            {"id": m["id"], "content": m["content"], "date": m["occurred"]}
            for m in memos
            if m["kind"] in ("经历", "心情", "约定", "决定")
        ][:5],
    }
    if not persist:
        return body
    with store.db(write=True) as db:
        db.execute(
            """INSERT INTO reviews VALUES(?,?,?,?,?,?,?) ON CONFLICT(period,start,end) DO UPDATE SET
            created=excluded.created,body=excluded.body,evidence=excluded.evidence""",
            (uid(), period, start, end, stamp(), encode(body), encode(refs)),
        )
    return body


def review_stamp(period, start):
    return period + "|" + datetime.fromisoformat(start).astimezone(TZ).date().isoformat()


def discard_expired_reviews(store):
    """A short-lived memory must not survive as a hidden copy in a saved recap."""
    if store.row("SELECT 1 FROM memories WHERE expires IS NOT NULL AND expires<=? LIMIT 1", stamp()):
        store.run(
            """DELETE FROM reviews WHERE EXISTS(
            SELECT 1 FROM json_each(reviews.evidence) j JOIN memories m ON j.value='m:'||m.id
            WHERE m.expires IS NOT NULL AND m.expires<=?)""",
            stamp(),
        )


def maintain_reviews(store, today=None):
    """Catch up locally after sleep. Archive recent days, weeks, months and every past year containing evidence."""
    if not store.settings().learning:
        return 0
    here = today or now().astimezone(TZ).date()
    while store.normalize() == 500:
        pass
    discard_expired_reviews(store)
    days = store.rows("""SELECT DISTINCT date(created,'localtime') AS d FROM turns
        UNION SELECT coalesce(nullif(occurred,''),date(created,'localtime')) FROM memories WHERE enabled
        UNION SELECT date(updated,'localtime') FROM goals
        UNION SELECT date(at,'localtime') FROM events WHERE kind IN ('技能运行','采纳','拒绝','撤销','执行异常')""")
    # Daily details for a week, weekly details for a month, monthly details for a year.
    # Older records are kept intact and can still be reviewed on demand at any granularity.
    periods = {}
    for row in days:
        if not row["d"]:
            continue
        day = date.fromisoformat(row["d"])
        if day >= here or day.year < 2:
            continue
        age = (here - day).days
        for period, limit in (("日", 7), ("周", 35), ("月", 366), ("年", None)):
            if limit is not None and age > limit:
                continue
            a, b = bounds(period, day)
            if datetime.fromisoformat(b).astimezone(TZ).date() <= here:
                periods[period, a, b] = day
    finished = {
        (r["period"], r["start"], r["end"])
        for r in store.rows("SELECT period,start,end FROM reviews WHERE created>=end")
    }
    skipped = {r["ref"] for r in store.rows("SELECT ref FROM events WHERE kind='略过回顾'")}
    count = 0
    for (period, a, b), day in sorted(periods.items(), key=lambda item: item[0][2]):
        if (period, a, b) in finished or review_stamp(period, a) in skipped:
            continue
        if not store.settings().learning:
            break
        if summarize(store, period, day):
            count += 1
    return count


def report_list(store, period=None, offset=0):
    discard_expired_reviews(store)
    if period:
        rows = store.rows(
            "SELECT * FROM reviews WHERE period=? ORDER BY start DESC LIMIT 30 OFFSET ?", period, offset
        )
    else:
        rows = store.rows("""SELECT * FROM reviews WHERE id IN
            (SELECT id FROM reviews ORDER BY created DESC LIMIT 60) OR id IN
            (SELECT id FROM reviews WHERE period='年' ORDER BY start DESC LIMIT 30)
            ORDER BY created DESC""")
    return [dict(r, body=json.loads(r["body"]), evidence=json.loads(r["evidence"])) for r in rows]


def library(store):
    rows = store.rows("SELECT * FROM skills ORDER BY updated DESC")
    feedback = defaultdict(Counter)
    issues = defaultdict(Counter)
    for turn in store.rows(
        "SELECT rating,feedback,meta FROM turns WHERE json_type(meta,'$.skill')='object'"
    ):
        metadata = json.loads(turn["meta"])
        use = metadata["skill"]
        stats = feedback[(use["id"], use["version"])]
        stats[turn["rating"]] += 1
        usage = metadata.get("usage", {})
        stats["tokens"] += usage.get("input", 0) + usage.get("output", 0)
        stats["seconds"] += usage.get("seconds", 0)
        stats["cost"] += usage.get("cost") or 0
        if turn["rating"] < 0:
            issues[(use["id"], use["version"])].update(insights.corrections(turn["feedback"]))
    for r in rows:
        r["versions"] = store.rows("SELECT * FROM versions WHERE skill=? ORDER BY version DESC", r["id"])
        for v in r["versions"]:
            v["data"] = json.loads(v["data"])
            v["report"] = json.loads(v["report"]) if v["report"] else None
            counts = feedback[(r["id"], v["version"])]
            n = counts[0] + counts[1] + counts[-1]
            v["results"] = {
                "runs": n,
                "good": counts[1],
                "bad": counts[-1],
                "tokens": counts["tokens"],
                "avg_seconds": round(counts["seconds"] / max(1, n), 1),
                "cost": round(counts["cost"], 5),
            }
            issue = issues[(r["id"], v["version"])].most_common(1)
            if issue and issue[0][1] >= 2 and store.settings().learning:
                addition = insights.CORRECTIONS[issue[0][0]][1]
                if addition not in v["data"]["steps"] and len(v["data"]["steps"]) + len(addition) < 1200:
                    v["improvement"] = {"hint": addition, "count": issue[0][1]}
    return rows


def graph(store):
    memos = store.rows(
        "SELECT * FROM memories WHERE enabled AND (expires IS NULL OR expires>?) ORDER BY updated DESC LIMIT 200",
        stamp(),
    )
    goals = store.rows("SELECT * FROM goals ORDER BY updated DESC LIMIT 80")
    data = [
        {
            "id": f"m:{m['id']}",
            "name": m["subject"] or m["content"][:20],
            "text": m["content"],
            "kind": m["kind"],
            "area": m["scope"],
            "date": m["occurred"] or m["created"],
        }
        for m in memos
    ]
    data.extend(
        {
            "id": f"g:{g['id']}",
            "name": g["title"],
            "text": g["title"] + g["description"],
            "kind": "目标",
            "area": g["area"],
            "date": g["updated"],
        }
        for g in goals
    )
    terms = [keywords(x["text"]) for x in data]
    links = []
    for i, x in enumerate(data):
        for j, y in enumerate(data[:i]):
            common = terms[i] & terms[j]
            if common or (x["area"] == y["area"] and x["area"] != "通用"):
                links.append(
                    {"a": x["id"], "b": y["id"], "reason": "、".join(sorted(common)[:4]) or x["area"]}
                )
    return {"nodes": data, "links": links}


def routes(store):
    api = APIRouter(prefix="/api")

    @api.get("/growth")
    def growth():
        drafts, observed = patterns(store)
        reports = report_list(store)
        return {
            "reports": reports,
            "skills": library(store),
            "drafts": drafts,
            "observed": observed,
            "templates": insights.rules(TEMPLATES),
            "pending": insights.pending(store),
            "feedback": store.rows(
                "SELECT id,question,rating,feedback,thread,created FROM turns WHERE rating!=0 OR feedback!='' ORDER BY created DESC LIMIT 80"
            ),
        }

    @api.get("/insights")
    def insight():
        _, observed = patterns(store)
        return {"pending": insights.pending(store), "observed": observed}

    @api.get("/graph")
    def network():
        return graph(store)

    @api.get("/reviews")
    def archive(period: Period, offset: int = Query(0, ge=0)):
        return report_list(store, period, offset)

    @api.post("/reviews")
    def review(body: Report):
        check(not body.day or body.day <= now().astimezone(TZ).date(), "请选择今天或更早的日期", 422)
        result = summarize(store, body.period, body.day)
        check(result, "这个时段还没有可回顾的记录", 422)
        start, end = bounds(body.period, body.day)
        store.run("DELETE FROM events WHERE kind='略过回顾' AND ref=?", review_stamp(body.period, start))
        row = store.row(
            "SELECT id FROM reviews WHERE period=? AND start=? AND end=?", body.period, start, end
        )
        check(row, "这份回顾的来源刚有变动，请重试", 409)
        return {**result, "id": row["id"]}

    @api.delete("/reviews/{key}")
    def delete(key: str):
        with store.db(write=True) as db:
            row = db.execute("SELECT period,start FROM reviews WHERE id=?", (key,)).fetchone()
            check(row)
            db.execute("DELETE FROM reviews WHERE id=?", (key,))
            store.note(
                "略过回顾", review_stamp(row["period"], row["start"]), "已删除回顾，不再自动生成", db=db
            )
        return {"ok": True}

    @api.post("/growth/decline")
    def decline(name: str):
        check(len(name) <= 40, "名称过长", 422)
        store.note("忽略建议", name, "略过一条学习建议")
        return {"ok": True}

    @api.post("/skills")
    def create(body: Recipe):
        return save(uid(), body, True)

    def save(key, body, new=False):
        t = stamp()
        with store.db(write=True) as db:
            if new:
                db.execute(
                    "INSERT INTO skills(id,name,created,updated) VALUES(?,?,?,?)", (key, body.name, t, t)
                )
            check(db.execute("UPDATE skills SET updated=? WHERE id=?", (t, key)).rowcount)
            n = db.execute(
                "SELECT COALESCE(max(version),0)+1 FROM versions WHERE skill=?", (key,)
            ).fetchone()[0]
            db.execute("INSERT INTO versions VALUES(?,?,?,NULL,?)", (key, n, body.model_dump_json(), t))
        return {"id": key, "version": n}

    @api.post("/skills/{key}/versions")
    def update(key: str, body: Recipe):
        return save(key, body)

    @api.post("/skills/{key}/{version}/test")
    async def compare(key: str, version: int, generate: bool = False):
        row = store.row("SELECT * FROM versions WHERE skill=? AND version=?", key, version)
        check(row)
        new = json.loads(row["data"])
        old = store.row(
            """SELECT v.* FROM versions v JOIN skills s ON s.current=v.version AND s.id=v.skill
            WHERE skill=? AND s.active=1 AND v.version!=?""",
            key,
            version,
        )
        previous = json.loads(old["data"]) if old else None
        cases = [
            (new["positive"], True),
            (new["negative"], False),
            ("这次请保持原样，" + new["positive"], False),
        ]
        results = []
        cfg = store.settings()
        for msg, expected in cases:
            entry = {
                "input": msg,
                "expected": expected,
                "previous": bool(previous and applies(previous, msg) and mood(msg, "自动") != "倾听"),
                "actual": applies(new, msg) and mood(msg, "自动") != "倾听",
            }
            results.append(entry)
        report = {
            "passed": all(t["actual"] == t["expected"] for t in results),
            "cases": results,
            "at": stamp(),
            "before": old["version"] if old else 0,
        }
        if generate:
            # A/B evaluation deliberately uses the same local model, neutral profile and canned samples.
            local = models.DEFAULT if cfg.model.startswith("cloud:") else cfg.model or models.DEFAULT
            neutral = cfg.model_copy(update={"max_tokens": 360, "temperature": 0, "personalization": False})
            report["model"] = local
            report["tokens"] = 0
            report["cost"] = 0
            report["concerns"] = []
            start = time.monotonic()
            for entry in results:
                state = mood(entry["input"], "自动")
                for output, spec, match in (
                    ("old", previous, entry["previous"]),
                    ("new", new, entry["actual"]),
                ):
                    if output == "new" and not entry["actual"] and not entry["previous"]:
                        entry["new"] = entry["old"]
                        entry["new_source"] = entry["old_source"]
                        continue
                    steps = spec["steps"] if match else ""
                    direct = grounding.direct_draft(entry["input"], steps)
                    try:
                        if direct:
                            entry[output] = direct
                            entry[output + "_tokens"] = 0
                            entry[output + "_source"] = "template"
                        else:
                            sys = prompt(neutral, "自动", state, [], skill=steps, evaluation=True)
                            sys += grounding.hints(entry["input"], state)
                            stats = models.Stats()
                            dialog = [
                                {"role": "system", "content": sys},
                                {"role": "user", "content": entry["input"]},
                            ]
                            entry[output] = "".join(
                                [piece async for piece in models.completion(dialog, local, neutral, stats)]
                            ).strip()
                            if not entry[output]:
                                raise ValueError("empty sample")
                            report["tokens"] += stats.input + stats.output
                            entry[output + "_tokens"] = stats.input + stats.output
                            entry[output + "_source"] = "model"
                            store.usage(local, stats.input, stats.output, stats.cost or 0)
                        if output == "new":
                            report["concerns"] += grounding.audit(entry["input"], entry[output])
                            if grounding.unverified_claim(entry[output]):
                                report["concerns"].append("候选回答声称执行了没有回执的操作。")
                    except Exception:
                        raise HTTPException(503, "本机模型暂时无法完成对比，请检查 Ollama。") from None
            compared = [r for r in results if r["actual"] or r["previous"]]
            report["compared"] = len(compared)
            report["changed"] = sum(r["new"].strip() != r["old"].strip() for r in compared)
            report["seconds"] = round(time.monotonic() - start, 2)
            report["concerns"] = list(dict.fromkeys(report["concerns"]))
            if report["concerns"]:
                report["passed"] = False
        elif row["report"]:
            verified = json.loads(row["report"])
            # Switching the active version must not erase a failed output check.
            if verified.get("model") and (
                verified.get("concerns") or verified.get("before") == report["before"]
            ):
                return verified
        store.run("UPDATE versions SET report=? WHERE skill=? AND version=?", encode(report), key, version)
        return report

    @api.post("/skills/{key}/switch")
    def switch(key: str, body: Choice):
        with store.db(write=True) as db:
            row = db.execute(
                "SELECT * FROM versions WHERE skill=? AND version=?", (key, body.version)
            ).fetchone()
            check(row)
            check(
                not body.active or (row["report"] and json.loads(row["report"])["passed"]),
                "请先通过适用场景检查",
                409,
            )
            db.execute(
                "UPDATE skills SET name=?,active=?,current=?,updated=? WHERE id=?",
                (json.loads(row["data"])["name"], body.active, body.version, stamp(), key),
            )
            store.note("技能", key, ("启用" if body.active else "停用") + f"第 {body.version} 版", db=db)
        return {"ok": True}

    @api.delete("/skills/{key}")
    def remove(key: str):
        check(store.run("DELETE FROM skills WHERE id=?", key))
        return {"ok": True}

    return api
