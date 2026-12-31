"""Transparent, read-only scheduling estimates calculated from the user's own PlanPilot."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .store import check

REQUEST = re.compile(
    r"(?:事情|工作|任务|项目|安排|日程|手上|待办).{0,18}(?:太多|好多|做不完|忙不过来|排不下|很满|超负荷|排满|怎么安排|怎么排|优先级|先做什么|忙不过来).{0,22}(?:排|帮我|怎么办|看看|先做|建议|规划|分析|梳理|理一理|取舍)"
    r"|(?:帮我|看看|分析|梳理|安排|检查|看下|整理).{0,10}(?:这周|本周|今天|近期|最近|当前|我的).{0,6}(?:工作量|工作负荷|任务安排|项目进度|工时|工作安排|工作记录|日程负荷|待办顺序)"
    r"|(?:planpilot|计划助手).{0,18}(?:分析工作|项目进度|工作量|优先级|工作记录|周报|本周总结|工作负担|负荷)",
    re.IGNORECASE,
)
WEEKLY = re.compile(r"周报|本周总结|这周.{0,6}(?:做了什么|完成了什么)")


def matches(message):
    return bool(
        REQUEST.search(message)
        and not re.search(
            "别看|别查|不要查|不要读|别读|举例|翻译|别给建议|先听我|不使用|不要用|不需要|不用查|不要参考|假如|如果我问",
            message,
        )
    )


def selected(data, fields):
    return [{k: r.get(k) for k in fields.split()} for r in data]


async def snapshot(plan, day: date, budget: int = 0, rest: int = 0):
    check(plan.connected, "请先连接本机 PlanPilot", 401)
    owner = plan.user
    start = day - timedelta(days=28)
    end = day + timedelta(days=6)

    async def get(path, params=None):
        return await plan.call("GET", "/api/v1/" + path, params=params, owner=owner)

    tasks = await get("tasks", {"date_from": str(start), "date_to": str(end)})
    hours = await get("work-hours", {"date_from": str(start), "date_to": str(day)})
    goals = await get("goals/progress")
    blocks = (await get("schedule/" + str(day)))["blocks"]
    check(plan.connected and plan.user == owner, "PlanPilot 账号已变更，请重新查看", 409)
    tasks = selected(
        tasks, "id title date done status priority estimatedMinutes actualMinutes goalId goalTitle version"
    )
    return calculate(tasks, hours, goals, blocks, day, budget, rest)


def calculate(tasks, hours, goals, blocks, day, budget, rest):
    stamp = day.isoformat()
    recent_start = (day - timedelta(days=6)).isoformat()
    history = [t for t in tasks if t["date"] < stamp]
    comparable = [
        t
        for t in history
        if t["done"] and (t.get("estimatedMinutes") or 0) > 0 and (t.get("actualMinutes") or 0) > 0
    ]
    projects = defaultdict(list)
    for t in comparable:
        projects[t["goalId"]].append(t)
    observations = []
    for group in projects.values():
        if len(group) < 3:
            continue
        ratio = median(t["actualMinutes"] / t["estimatedMinutes"] for t in group)
        observations.append(
            {
                "project": group[0]["goalTitle"],
                "samples": len(group),
                "percent": round((ratio - 1) * 100),
                "confidence": "样本较多" if len(group) >= 10 else "样本有限",
                "examples": selected(
                    sorted(group, key=lambda t: t["date"], reverse=True)[:5],
                    "title date actualMinutes estimatedMinutes",
                ),
            }
        )
    observations.sort(key=lambda item: -abs(item["percent"]))
    timely = [h for h in hours if h["work_date"] < stamp and h["duration_minutes"] > 0]
    timeline = []
    week = [t for t in tasks if recent_start <= t["date"] <= stamp]
    for d in range(7):
        on = str(day + timedelta(days=d))
        todo = [t for t in tasks if t["date"] == on and not t["done"]]
        timeline.append(
            {
                "date": on,
                "pending": len(todo),
                "minutes": sum(t.get("estimatedMinutes") or 0 for t in todo),
                "unestimated": sum(not t.get("estimatedMinutes") for t in todo),
            }
        )
    total = max(0, budget - rest) if budget else None
    prior = [t for t in history if not t["done"]]
    pending = [t for t in tasks if t["date"] <= stamp and not t["done"]]
    deadlines = {g["goal_id"]: g["deadline"] for g in goals}

    def key(t):
        return (
            {"high": 0, "medium": 1, "low": 2}.get(t["priority"], 1),
            deadlines.get(t["goalId"]) or "9999",
            t["date"],
            t["title"],
        )

    queue = sorted(pending, key=key)
    busy = round(
        sum(
            b["durationMinutes"] * (1 - b.get("progress", 0))
            for b in blocks
            if not any(t["id"] == b.get("taskId") for t in tasks if t["date"] == stamp)
        )
    )
    remaining = total - busy - timeline[0]["minutes"] if total is not None else None
    return {
        "date": stamp,
        "start": str(day - timedelta(days=28)),
        "week_start": recent_start,
        "days": timeline,
        "budget": budget,
        "rest": rest,
        "non_task_minutes": busy,
        "remaining": remaining,
        "overdue": len(prior),
        "queue": queue,
        "history": selected(week, "id title goalTitle date done estimatedMinutes actualMinutes"),
        "done": sum(bool(t["done"]) for t in week),
        "total": len(week),
        "projects": selected(
            goals,
            "goal_id title deadline total_tasks completed_tasks debt_count streak_days estimated_completion_date",
        ),
        "workdays": len(timely),
        "median_workday": round(median(h["duration_minutes"] for h in timely)) if timely else None,
        "estimates": observations[:10],
        "hours": selected(hours, "work_date start_time end_time duration_minutes ends_next_day"),
        "blocks": selected(blocks, "label startHour durationMinutes taskId progress"),
    }


def overview(data, weekly=False):
    """A checkable first recommendation, with no automatic plan changes or LLM upload."""
    lines = []
    if weekly:
        lines.append(f"**{data['week_start']} 至 {data['date']} · 工作回顾**")
        lines.append(f"PlanPilot 这 7 天记录了 {data['total']} 项任务，其中 {data['done']} 项已完成。")
        for done, title in ((True, "已完成"), (False, "尚待处理")):
            subset = [t for t in data["history"] if t["done"] == done]
            if subset:
                lines.append(
                    "**"
                    + title
                    + "**\n"
                    + "\n".join(f"- {t['date']} · {t['goalTitle']} · {t['title']}" for t in subset[:12])
                )
                if len(subset) > 12:
                    lines.append(f"另有 {len(subset) - 12} 项，可以在工作量页查看。")
        if data["total"]:
            lines.append("统计按任务安排日期归类，实际完成日可能不同。")
        return "\n\n".join(lines)
    today = data["days"][0]
    lines.append(
        f"按 PlanPilot 的记录，{data['date']} 还有 **{today['pending']} 项**，合计预计 {today['minutes']} 分钟。过去 28 天另有 {data['overdue']} 项过期未完成。"
    )
    if today["unestimated"]:
        lines.append(f"还有 {today['unestimated']} 项没写预计时间，以上合计没有算入。")
    if data["remaining"] is not None:
        delta = data["remaining"]
        gap = f"超出 {abs(delta)} 分钟" if delta < 0 else f"还有 {delta} 分钟余量"
        lines.append(
            f"按你设的 {data['budget']} 分钟，留出 {data['rest']} 分钟休息，扣掉 {data['non_task_minutes']} 分钟的其他日程，今天{gap}。逾期任务还没算进去。"
        )
    elif today["pending"]:
        lines.append("还没有设定可用时间。我先按优先级、项目截止日和安排日期排序，给休息留出空间。")
    if data["queue"]:
        lines.append(
            "**建议先看这几件事**\n"
            + "\n".join(
                f"{i + 1}. {t['title']} · {t['goalTitle']} · {t['estimatedMinutes'] or '待估'} 分钟"
                + ("（逾期）" if t["date"] < data["date"] else "")
                for i, t in enumerate(data["queue"][:3])
            )
        )
        if data["remaining"] is not None and data["remaining"] < 0:
            movable = [
                t for t in reversed(data["queue"]) if t["date"] == data["date"] and t["priority"] != "high"
            ]
            if movable:
                candidate = min(data["days"][1:], key=lambda d: d["minutes"])
                lines.append(
                    f"如果截止日允许，可以先考虑把「{movable[0]['title']}」移到 {candidate['date']}。那天记录的待办预计 {candidate['minutes']} 分钟，还需要核对其他约会。"
                )
    if data["estimates"]:
        item = data["estimates"][0]
        if item["percent"] >= 15:
            lines.append(
                f"「{item['project']}」有 {item['samples']} 项可对照的已完成任务，实际用时相对预估的中位数高出 {item['percent']}%。这类任务可以多留一些时间。"
            )
    if not data["queue"] and not data["blocks"]:
        lines.append("这里没有排到今天的待办和日程。其他日历还没有算进来。")
    lines.append("以上是只读分析。任务日期和状态都没改动。")
    return "\n\n".join(lines)
