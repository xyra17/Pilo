"""Read-only, verifiable personal histories for direct questions about the past."""

from __future__ import annotations

import re
from datetime import datetime, timedelta

from .growth import bounds, summarize
from .memory import NEVER, PUBLIC, QUOTED
from .store import now, stamp
from .today import TZ

REQUEST = re.compile(
    r"(过去(?:的)?一[年周天]|过去一年里|过去[一1]个月|最近一[年周]|上[周月]|上个月|去年|本月|今年|这一年|这周|这一个月|这[一]周|昨天|今天)"
)
REVIEW = re.compile(
    r"回顾|复盘|我.{0,15}(?:进步|变化|改变|坚持了|做了什么|完成了什么|做过什么|成长|哪些决定|记住了什么)|总结.{0,8}(?:我们|我自己|我个人|我的成长)"
)


def lookup(store, message):
    q = QUOTED.sub("", message)
    if (
        NEVER.search(q)
        or PUBLIC.search(q)
        or re.search(
            "公司|客户|项目|任务记录|工作量|PlanPilot|别查|别看|不要看|不要读|假如|如果我|翻译|举例|写一篇",
            q,
            re.IGNORECASE,
        )
    ):
        return None
    if re.search(
        r"(?:你|Pilo).{0,8}(?:学会了什么|学到了什么|进步了什么|学会了哪些|学到了哪些|有什么进步|有哪些改进|改进了什么|学会了哪些技能)",
        q,
        re.IGNORECASE,
    ):
        skills = store.rows(
            """SELECT name,current FROM skills WHERE active=1 ORDER BY updated DESC LIMIT 6"""
        )
        rules = store.rows(
            """SELECT content FROM memories WHERE kind='偏好' AND enabled
            AND scope='通用' AND (expires IS NULL OR expires>?) AND subject IN
            ('称呼','回复长度','倾听方式','讨论决定','建议方式') ORDER BY updated DESC LIMIT 5""",
            stamp(),
        )
        lines = []
        if skills:
            lines.append(
                "**你已经启用的方法**\n"
                + "\n".join(f"- {v['name']} · 第 {v['current']} 版" for v in skills)
            )
        if rules:
            lines.append("**你确认过的相处方式**\n" + "\n".join("- " + row["content"] for row in rules))
        return {"kind": "growth", "label": "看看 Pilo 的成长"}, "\n\n".join(
            lines
        ) or "还没有你确认过的相处偏好或启用的技能。我会把值得尝试的做法留给你挑选。"
    if re.search(
        r"(?:我们|咱们|一起).{0,12}(?:经历过什么|有哪些共同经历|做过哪些事|一起做过什么|留下了哪些回忆|共同的回忆)",
        q,
    ) and not REQUEST.search(q):
        moments = store.rows(
            """SELECT content,coalesce(nullif(occurred,''),date(created,'localtime')) AS d
            FROM memories WHERE kind='经历' AND enabled AND (expires IS NULL OR expires>?) ORDER BY d DESC LIMIT 6""",
            stamp(),
        )
        return {"kind": "memories", "label": "打开记忆"}, "在你选过的经历里，有这些片段。\n\n" + "\n".join(
            f"- {v['d']} · {v['content']}" for v in moments
        ) if moments else "还没有你确认过的经历。聊天时，点回答下方的小书签就可以留下一个片段。"
    if re.search(
        r"(?:你|Pilo).{0,6}(?:记住了|记得|了解).{0,4}(?:我什么|我的哪些|我的什么|关于我的|我的偏好)|(?:我|关于我).{0,3}(?:有哪些|有几条)(?:偏好|记忆)",
        q,
        re.IGNORECASE,
    ):
        rows = store.rows(
            "SELECT kind,content FROM memories WHERE enabled AND (expires IS NULL OR expires>?) ORDER BY updated DESC LIMIT 6",
            stamp(),
        )
        if not rows:
            return {"kind": "memories", "label": "查看记忆"}, "目前还没有你确认过的长期记忆。"
        return {
            "kind": "memories",
            "label": "查看并管理记忆",
        }, "最近确认的记忆里，有这些内容。\n\n" + "\n".join(f"- {r['kind']} · {r['content']}" for r in rows)
    match = REQUEST.search(q)
    if not (match and REVIEW.search(q)):
        return None
    text = match[0]
    today = now().astimezone(TZ).date()
    day = today
    period = "年" if "年" in text else "月" if "月" in text else "周" if "周" in text else "日"
    if text.startswith(("最近", "过去")):
        length = {"年": 365, "月": 30, "周": 7, "日": 1}[period]
        start, end = [
            stamp(datetime.combine(d, datetime.min.time(), tzinfo=TZ))
            for d in (today - timedelta(days=length - 1), today + timedelta(days=1))
        ]
    else:
        if text == "去年":
            day = today.replace(month=1, day=1) - timedelta(days=1)
        if text.startswith("上") and "月" in text:
            day = today.replace(day=1) - timedelta(days=1)
        if text == "上周":
            day -= timedelta(days=7)
        if text == "昨天":
            day -= timedelta(days=1)
        start, end = bounds(period, day)
    recap = summarize(store, period, persist=False, interval=(start, end))
    action = {"kind": "growth", "label": "打开成长回顾"}
    if not recap:
        return action, "这段时间还没有足够的本机记录可供回顾。我没法据此判断你发生了哪些变化。"
    a = datetime.fromisoformat(start).astimezone(TZ).date()
    b = min(today, (datetime.fromisoformat(end).astimezone(TZ) - timedelta(seconds=1)).date())
    lines = [f"**{a}" + (f" 至 {b}" if a != b else "") + " · 本机记录**", *recap["lines"]]
    if recap["changes"]:
        lines.append(
            "**你确认过的变化**\n"
            + "\n".join(f"- 从「{c['previous']}」到「{c['content']}」" for c in recap["changes"][:6])
        )
    if recap["moments"]:
        lines.append("**你选择留下的片段**\n" + "\n".join("- " + m["content"] for m in recap["moments"]))
    if not recap["changes"] and not recap["moments"]:
        lines.append("现有记录能说明我们聊过什么，暂时不足以判断你个人最大的变化。")
    return action, "\n\n".join(lines)
