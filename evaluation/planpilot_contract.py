"""Run *only* in a disposable PlanPilot backend copy with its in-memory test fixtures."""

import uuid
from datetime import date, timedelta

import httpx
import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport
from src.main import app

from pilo.plan import Login, Plan, routes
from pilo.store import Settings, Store


@pytest.mark.asyncio
async def test_bridge_against_actual_asgi(client, tmp_path):
    store = Store(tmp_path / "empty.db")
    store.configure(Settings(allow_plan=True))
    who = uuid.uuid4().hex[:12]
    user = {"email": who + "@test.com", "username": who, "password": "testpass123"}
    assert (await client.post("/api/v1/auth/register", json=user)).status_code == 201
    plan = Plan(store, transport=ASGITransport(app=app, client=("contract-test", 123)))
    await plan.login(Login(identifier=who, password=user["password"]))
    assert plan.connected and plan.name == who
    day = date.today().isoformat()
    change = (date.today() + timedelta(days=1)).isoformat()
    args = {"owner": plan.user, "title": "Pilo 合约验收", "date": day, "priority": "medium"}
    created = await plan.perform("plan_add", args)
    assert created["item"]["title"] == args["title"]
    change_args = {"owner": plan.user, "before": created["item"], "changes": {"date": change}}
    changed = await plan.perform("plan_update", change_args)
    assert changed["item"]["date"] == change
    with pytest.raises(HTTPException) as stale:
        await plan.perform("plan_update", change_args)
    assert stale.value.status_code == 409
    await plan.undo("plan_update", change_args, changed)
    reverted = await plan.task(created["item"]["id"], day, plan.user)
    assert reverted["date"] == day
    complete_args = {"owner": plan.user, "before": reverted, "changes": {"done": True}}
    done = await plan.perform("plan_update", complete_args)
    assert done["item"]["done"] is True
    await plan.undo("plan_update", complete_args, done)
    latest = await plan.task(created["item"]["id"], day, plan.user)
    assert latest["done"] is False
    await plan.undo("plan_add", args, {"item": latest})
    assert not any(t["id"] == latest["id"] for t in await plan.tasks(day))
    note = await plan.perform(
        "plan_note", {"owner": plan.user, "title": "测试笔记", "content": "合约测试，仅保留在内存。"}
    )
    assert note["item"]["id"]
    pilo = FastAPI()
    pilo.include_router(routes(store, plan))
    async with httpx.AsyncClient(transport=ASGITransport(app=pilo), base_url="http://127.0.0.1") as c:
        assert (await c.get("/api/plan/tasks", params={"date": day})).status_code == 200
        assert (await c.get("/api/plan/goals")).status_code == 200
        run = await c.post("/api/plan/runs", json={"request": "列出今天的工作任务，预览明天的安排。"})
        assert run.status_code == 200, run.text[:200]
        assert (await c.get("/api/plan/runs/" + run.json()["id"])).status_code == 200
        assert (await c.post("/api/plan/logout")).status_code == 200
        assert not plan.connected


@pytest.mark.asyncio
async def test_agent_v2_bridge_rechecks_preview_and_undo(client, db, tmp_path):
    from src.core.agent_v2.orchestrator import advance_run

    store = Store(tmp_path / "v2.db")
    store.configure(Settings(allow_plan=True))
    account = uuid.uuid4().hex[:12]
    data = {"email": account + "@test.com", "username": account, "password": "synthetic-login-137"}
    assert (await client.post("/api/v1/auth/register", json=data)).status_code == 201
    pilot = Plan(store, transport=ASGITransport(app=app, client=("contract-test-2", 123)))
    await pilot.login(Login(identifier=account, password=data["password"]))
    goal = await pilot.call(
        "POST",
        "/api/v1/goals",
        body={
            "title": "阅读练习",
            "type": "skill",
            "deadline": (date.today() + timedelta(days=200)).isoformat(),
            "daily_hours": 1.0,
        },
    )
    old = (date.today() - timedelta(days=3)).isoformat()
    created = await pilot.call(
        "POST",
        "/api/v1/tasks",
        body={
            "title": "补做逾期练习",
            "goalId": goal["id"],
            "estimatedMinutes": 45,
            "date": old,
            "priority": "high",
        },
    )
    pilo = FastAPI()
    pilo.include_router(routes(store, pilot))
    try:
        async with httpx.AsyncClient(transport=ASGITransport(app=pilo), base_url="http://127.0.0.1") as c:
            checked = await c.get(
                "/api/plan/workload", params={"day": str(date.today()), "budget": 180, "rest": 30}
            )
            assert checked.status_code == 200, checked.text[:400]
            assert checked.json()["overdue"] == 1 and checked.json()["remaining"] == 150
            detail = await c.get("/api/plan/goals/" + goal["id"])
            assert detail.status_code == 200 and detail.json()["tasks"][0]["id"] == created["id"]
            run = (
                await c.post(
                    "/api/plan/runs",
                    json={
                        "request": "检查我最近两周的执行情况，把落后的任务重新安排到下周。周三晚上不要排任务，修改前让我确认。",
                        "goal_id": goal["id"],
                    },
                )
            ).json()
            path = "/api/plan/runs/" + run["id"]
            await advance_run(db, user_id=pilot.user, run_id=run["id"])
            proposal = (await c.get(path)).json()
            assert proposal["status"] == "waiting_approval", proposal["status"]
            ap = proposal["approvals"][0]
            edit = ap["change_set"]["operations"][0]
            assert edit["before"] == old and edit["entity_id"] == created["id"]
            expected = {
                "approval_id": ap["id"],
                "change_hash": ap["change_hash"],
                "change_set_version": ap["change_set_version"],
                "run_state_version": proposal["state_version"],
            }
            assert (
                await c.post(
                    path + "/review?accept=true",
                    json={**expected, "run_state_version": expected["run_state_version"] + 1},
                )
            ).status_code == 409
            assert (await pilot.task(created["id"], old, pilot.user))["date"] == old
            accepted = await c.post(path + "/review?accept=true", json=expected)
            assert accepted.status_code == 200, accepted.text[:450]
            assert accepted.json()["status"] == "queued"
            await advance_run(db, user_id=pilot.user, run_id=run["id"])
            finished = (await c.get(path)).json()
            assert finished["status"] == "completed" and finished["result"]["undo_available"]
            assert (await pilot.task(created["id"], edit["after"], pilot.user))["date"] == edit["after"]
            restored = await c.post(path + "/undo")
            assert restored.json()["status"] == "rolled_back", restored.text[:300]
            assert (await pilot.task(created["id"], old, pilot.user))["date"] == old
    finally:
        await pilot.close()
