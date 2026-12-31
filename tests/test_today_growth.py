from datetime import datetime, timedelta

import pytest
from conftest import ask

from pilo.growth import TEMPLATES, applies, select_skill
from pilo.store import Settings, Store, now, stamp
from pilo.today import TZ, Reminder, next_due, parse_reminder, schedule, tick


def clock(year, month, day, hour=12, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=TZ)


@pytest.mark.parametrize(
    "text,title,hour,minute,day,period",
    [
        ("请明早九点提醒我看一遍。汇报完别主动追问。", "看一遍", 9, 0, 29, "一次"),
        ("明晚八点半提醒我带伞", "带伞", 20, 30, 29, "一次"),
        ("十分钟后提醒我看烤箱", "看烤箱", 12, 10, 28, "一次"),
        ("每周三下午三点提醒我去健身", "去健身", 15, 0, 30, "每周"),
        ("每天 17:15 提醒我看日程", "看日程", 17, 15, 28, "每天"),
        ("明天上午十点半提醒我去办公室", "去办公室", 10, 30, 29, "一次"),
    ],
)
def test_chinese_times(text, title, hour, minute, day, period):
    r = parse_reminder(text, clock(2026, 12, 28))
    assert r["title"] == title and datetime.fromisoformat(r["due"]) == clock(2026, 12, day, hour, minute)
    assert r["period"] == period


@pytest.mark.parametrize(
    "text",
    [
        "明天别提醒我了",
        "不要提醒我明天八点的事",
        "她说“九点提醒我喝水”",
        "提醒我早点上班",
        "今天上午九点提醒我开会",
        "晚上二十五点提醒我睡觉",
    ],
)
def test_no_guessing_or_negation(text):
    assert parse_reminder(text, clock(2026, 12, 28)) is None


def test_recurrence_month_anchor_and_leap_year():
    feb = next_due(stamp(clock(2028, 1, 31, 9)), "每月", 31, clock(2028, 1, 31, 10))
    assert feb == stamp(clock(2028, 2, 29, 9))
    assert next_due(feb, "每月", 31, clock(2028, 2, 29, 10)) == stamp(clock(2028, 3, 31, 9))
    assert next_due(feb, "每年", 29, clock(2028, 3, 1)) == stamp(clock(2029, 2, 28, 9))
    friday = clock(2027, 1, 1, 9)
    assert next_due(stamp(friday), "工作日", 1, friday) == stamp(clock(2027, 1, 4, 9))


def test_schedule_dedupe_restart_quiet_quota_and_cancel(db, client):
    due = now().astimezone(TZ) + timedelta(days=3)
    due = due.replace(hour=23, minute=5)
    db.configure(Settings(daily_limit=1))
    regular = Reminder(title="按时提醒", due=due)
    ref = schedule(db, regular)
    assert schedule(db, regular) == {"id": ref["id"], "duplicate": True}
    for n in range(2):
        schedule(db, Reminder(title=f"有空再问{n}", due=due, kind="关心"))
    cancelled = schedule(db, Reminder(title="稍后取消", due=due))
    assert client.delete("/api/reminders/" + cancelled["id"]).status_code == 200
    assert len(tick(db, due)) == 1
    assert db.rows("SELECT title FROM notices") == [{"title": "按时提醒"}]
    again = Store(db.path)
    assert not tick(again, due)
    tomorrow = (due + timedelta(days=1)).replace(hour=10)
    assert len(tick(db, tomorrow)) == 1
    assert not tick(db, tomorrow + timedelta(minutes=4))
    assert len(tick(db, tomorrow + timedelta(days=1))) == 1
    assert not tick(db, tomorrow + timedelta(days=2))
    assert len(db.rows("SELECT * FROM notices")) == 3


def test_recovery_does_not_flood_missed_days(db):
    due = now() + timedelta(hours=2)
    schedule(db, Reminder(title="每日检查", period="每天", due=due))
    later = due + timedelta(days=12, minutes=3)
    assert len(tick(db, later)) == 1 and not tick(db, later)
    assert db.row("SELECT due FROM reminders")["due"] == stamp(due + timedelta(days=13))


def test_feedback_pagination_excludes_normalized_before_limit(db):
    with db.db(write=True) as conn:
        for i in range(501):
            db.note("拒绝", f"e-{i}", "拒绝", db=conn)
        conn.execute("UPDATE events SET at='2026-12-28T10:00:00+08:00'")
    assert [db.normalize(), db.normalize(), db.normalize()] == [500, 1, 0]
    assert Store(db.path).normalize() == 0


def recipe(scope):
    n, k, s, p, x = TEMPLATES[scope]
    return {"name": n, "trigger": k, "steps": s, "positive": p, "negative": x, "scope": scope}


@pytest.mark.parametrize("scope", list(TEMPLATES))
def test_shipped_templates_isolate_positive_negative_override(scope):
    data = recipe(scope)
    assert applies(data, data["positive"])
    assert not applies(data, data["negative"])
    assert not applies(data, "这次请保持原样，" + data["positive"])


def test_skill_lifecycle_with_real_context_and_source_feedback(client, db, llm):
    spec = recipe("领导汇报")
    for i in range(3):
        ask(client, spec["positive"] + str(i))
    g = client.get("/api/growth").json()
    assert g["drafts"][0]["count"] == 3 and len(g["drafts"][0]["evidence"]) == 3
    result = client.post("/api/skills", json=spec).json()
    key = result["id"]
    sub = "/api/skills/" + key
    assert not select_skill(db, spec["positive"])
    assert client.post(sub + "/switch", json={"version": 1}).status_code == 409
    test = client.post(sub + "/1/test?generate=true").json()
    assert test["passed"] and all(x["old"] and x["new"] for x in test["cases"])
    assert client.post(sub + "/switch", json={"version": 1}).status_code == 200
    a = ask(client, spec["positive"])
    assert spec["steps"] in llm[-1][0][0]["content"]
    assert a["meta"]["skill"]["version"] == 1
    assert not ask(client, "这次请保持原样，" + spec["positive"])["meta"]["skill"]
    assert not ask(client, "今天跑步开心")["meta"]["skill"]
    newer = {**spec, "steps": "开头先写三条结论，保持简明。"}
    assert client.post(sub + "/versions", json=newer).json()["version"] == 2
    assert select_skill(db, spec["positive"])["version"] == 1
    assert client.post(sub + "/2/test").json()["passed"]
    client.post(sub + "/switch", json={"version": 2})
    b = ask(client, spec["positive"])
    assert newer["steps"] in llm[-1][0][0]["content"]
    client.post("/api/turns/" + b["id"] + "/feedback", json={"rating": -1, "feedback": "希望更短"})
    data = client.get("/api/growth").json()
    assert data["skills"][0]["versions"][0]["results"]["bad"] == 1
    assert client.post(sub + "/switch", json={"version": 1}).status_code == 200
    assert select_skill(db, spec["positive"])["version"] == 1
    client.post(sub + "/switch", json={"version": 1, "active": False})
    assert not select_skill(db, spec["positive"])


def test_habits_reports_graph_erasure(client, db, llm):
    assert client.post("/api/reviews", json={"period": "日"}).status_code == 422
    a = ask(client, "今天要学做饭，试试新的早餐", mode="专注")
    client.post("/api/turns/" + a["id"] + "/feedback", json={"rating": -1, "feedback": "再简单一点"})
    client.post(
        "/api/memories",
        json={"kind": "经历", "content": "和同学一起做早餐", "scope": "生活", "origin": a["id"]},
    )
    g = client.post("/api/goals", json={"area": "生活", "title": "做好早餐", "progress": 16}).json()
    graph = client.get("/api/graph").json()
    assert len(graph["nodes"]) == 2 and graph["links"][0]["reason"]
    for period in "日周月年":
        r = client.post("/api/reviews", json={"period": period}).json()
        assert r["negative"] == 1 and r["moments"]
    assert len(client.get("/api/growth").json()["reports"]) == 4
    client.delete("/api/threads/" + a["thread"])
    growth_data = client.get("/api/growth").json()
    assert not growth_data["feedback"] and not growth_data["reports"]
    assert "再简单一点" not in str(growth_data)
    assert client.delete("/api/goals/" + g["id"]).status_code == 200


def test_automatic_relationship_nudges_are_opt_in_and_quiet(db, client):
    from pilo.memory import Memo, Memory

    at = now().astimezone(TZ).replace(hour=14, minute=0, second=0, microsecond=0)
    Memory(db).save(
        Memo(content="我决定学习一门新语言", kind="决定", occurred=at.date() - timedelta(days=1))
    )
    Memory(db).save(Memo(content="阶段性的记录", kind="事实", expires=now() + timedelta(days=1)))
    assert not tick(db, at)
    db.configure(
        Settings(nudge_decisions=True, nudge_memories=True, focus_until=stamp(at + timedelta(minutes=10)))
    )
    assert not tick(db, at)
    assert len(tick(db, at + timedelta(minutes=15))) == 2
    msg = next(n for n in client.get("/api/today").json()["notices"] if n["kind"] == "决定")
    assert "学习一门" not in str(msg)
    assert client.post("/api/notices/" + msg["id"] + "/mute").status_code == 200
    assert not db.settings().nudge_decisions and db.settings().nudge_memories


def test_routines_pause_resume_refresh_data_without_model_calls(client, db, llm):
    t = now().astimezone(TZ) + timedelta(days=2)
    t = t.replace(hour=9, minute=5)
    item = client.post(
        "/api/reminders", json={"title": "早晨梳理", "period": "每天", "kind": "晨间梳理", "due": stamp(t)}
    ).json()
    uri = "/api/reminders/" + item["id"] + "/toggle"
    assert client.post(uri).json()["state"] == "paused"
    assert not tick(db, t)
    assert client.post(uri).json()["state"] == "active"
    schedule(db, Reminder(title="下午去取书", due=t + timedelta(hours=3)))
    assert len(tick(db, t)) == 1
    notice = client.get("/api/today").json()["notices"][0]
    assert "1 件事" in notice["detail"] and not llm
    assert not tick(db, t)
    assert len(tick(db, t + timedelta(days=1))) == 2
    assert len(db.rows("SELECT * FROM notices WHERE kind='晨间梳理'")) == 2
    assert client.delete("/api/reminders/" + item["id"]).status_code == 200
    assert not db.rows("SELECT * FROM notices WHERE kind='晨间梳理'")


def test_edited_suggestion_links_actual_reminder_to_source(client, llm):
    a = ask(client, "明早九点提醒我去开会")
    item = client.post(
        "/api/reminders", json={**a["meta"]["reminder"], "title": "核对材料", "origin": a["id"]}
    ).json()
    meta = client.get("/api/threads/" + a["thread"]).json()["turns"][0]["meta"]
    assert "reminder" not in meta and meta["reminder_id"] == item["id"]
