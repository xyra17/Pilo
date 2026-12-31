from datetime import date, timedelta

import pytest
from conftest import ask

from pilo import workload
from pilo.store import Settings


def task(day, title, done=False, est=40, actual=None, priority="medium"):
    return {
        "id": title,
        "title": title,
        "priority": priority,
        "estimatedMinutes": est,
        "actualMinutes": actual,
        "done": done,
        "date": str(day),
        "goalId": "proj",
        "goalTitle": "读书笔记",
    }


def test_estimation_and_time_budget_with_outliers():
    day = date(2026, 5, 2)
    tasks = [
        task(day, "修稿", est=90),
        task(day, "交稿", est=30, priority="high"),
        task(day - timedelta(days=1), "沟通"),
    ]
    tasks += [
        task(day - timedelta(days=i + 1), "写稿" + str(i), True, 30, v) for i, v in enumerate([45, 45, 500])
    ]
    blocks = [
        {"taskId": "修稿", "durationMinutes": 90},
        {"taskId": None, "durationMinutes": 30, "progress": 0.5},
    ]
    data = workload.calculate(tasks, [], [], blocks, day, 120, 20)
    assert data["remaining"] == -35 and data["non_task_minutes"] == 15 and data["overdue"] == 1
    assert data["estimates"][0]["percent"] == 50
    assert data["queue"][0]["title"] == "交稿"
    assert "超出 35 分钟" in workload.overview(data)
    assert "写稿0" in workload.overview(data, True)
    assert "改动" in workload.overview(data)


@pytest.mark.parametrize(
    "q,yes",
    [
        ("最近我感觉事情太多了，你帮我看看应该怎么安排。", True),
        ("帮我梳理一下最近的工作量。", True),
        ("别查今天的工作量，我只是想聊聊。", False),
        ("请翻译：帮我看看今天的工作量", False),
        ("查看 PlanPilot 的项目进度", True),
    ],
)
def test_direct_requests(q, yes):
    assert workload.matches(q) == yes


def test_no_account_or_disallowed_conversation_never_reads_planpilot(client, app, db, llm):
    q = "最近我感觉事情太多了，你帮我看看应该怎么安排。"
    disconnected = ask(client, q)
    assert disconnected["meta"]["action"]["section"] == "工作量" and not llm
    db.configure(Settings(allow_plan=True))
    app.state.plan.user = "local"
    app.state.plan.client = object()
    calls = []

    async def call(method, path, params=None, owner=None):
        assert owner == "local" and method == "GET"
        calls.append(path)
        if path.endswith("tasks"):
            return [task(date.today(), "先整理资料", est=100)]
        if "/schedule/" in path:
            return {"blocks": []}
        return []

    app.state.plan.call = call
    answer = ask(client, q)
    assert "先整理资料" in answer["answer"] and len(calls) == 4 and not llm
    assert not ask(client, q, temporary=True)["meta"]["action"]
    assert not ask(client, q, mode="倾听")["meta"]["action"]
    assert len(calls) == 4
