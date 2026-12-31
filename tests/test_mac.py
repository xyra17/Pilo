from datetime import timedelta
from email.message import EmailMessage
from unittest.mock import AsyncMock

import pytest
from conftest import ask

from pilo import documents, mac, today
from pilo.store import Settings, now, stamp


def preview(client, kind, payload):
    r = client.post("/api/actions", json={"kind": kind, "payload": payload})
    assert r.status_code == 200, r.text
    return r.json()


def approve(client, card):
    return client.post(f"/api/actions/{card['id']}/approve", json={"digest": card["digest"]}).json()


@pytest.mark.asyncio
async def test_calendar_helper_no_permission_request():
    if mac.available():
        assert await mac.bridge("self-test") == {"ok": True}
        assert (await mac.bridge("status"))["authorization"] in ("new", "limited", "denied", "full")


def test_calendar_default_off_and_cannot_be_enabled_by_regular_patch(client, db, monkeypatch):
    poll = AsyncMock(return_value={"authorization": "denied"})
    monkeypatch.setattr(mac, "bridge", poll)
    assert client.patch("/api/settings", json={"calendar_link": True}).status_code == 403
    assert client.get("/api/mac/calendar?day=2026-12-12").status_code == 403
    poll.assert_not_called()
    assert client.post("/api/mac/calendar/connect").status_code == 403
    poll.assert_called_once_with("request")
    assert not db.settings().calendar_link


def test_confirm_create_move_recheck_and_undo_calendar(client, db, monkeypatch):
    monkeypatch.setattr(mac.sys, "platform", "darwin")
    calls = []
    start = now().replace(microsecond=0) + timedelta(hours=1)

    def event(start):
        return {
            "id": "e1",
            "title": "练习",
            "start": stamp(start),
            "end": stamp(start + timedelta(hours=1)),
            "busy": True,
            "version": 42.0,
            "all_day": False,
            "editable": True,
            "calendar": "个人",
            "calendar_id": "c1",
        }

    item = event(start)

    async def bridge(op, **kw):
        calls.append((op, kw))
        if op == "request":
            return {"authorization": "full"}
        if op == "day":
            return {"calendars": [{"id": "c1", "title": "个人"}], "events": [item]}
        if op in ("create", "move"):
            return {"item": {**item, "start": kw["start"], "end": kw["end"]}}
        if op == "remove-created":
            return {"removed": True}
        raise AssertionError(op)

    monkeypatch.setattr(mac, "bridge", bridge)
    assert client.post("/api/mac/calendar/connect").status_code == 200
    params = {k: item[k] for k in ("title", "calendar_id", "start", "end")}
    card = preview(client, "calendar_new", params)
    assert calls[-1][0] == "day" and all(c[0] != "create" for c in calls)
    assert approve(client, card)["result"]["undo"] and calls[-1][0] == "create"
    assert approve(client, card)["state"] == "done" and sum(1 for c in calls if c[0] == "create") == 1
    assert client.post("/api/actions/" + card["id"] + "/undo").status_code == 200
    assert calls[-1][0] == "remove-created"
    params.update(
        {
            "id": "e1",
            "version": 42,
            "start": stamp(start + timedelta(days=1)),
            "end": stamp(start + timedelta(days=1, hours=1)),
        }
    )
    change = preview(client, "calendar_move", params)
    assert change["payload"]["before"]["title"] == "练习"
    assert approve(client, change)["state"] == "done"
    assert calls[-1][1]["before"] == item
    assert client.post("/api/actions/" + change["id"] + "/undo").status_code == 200
    assert calls[-1][0] == "move" and calls[-1][1]["start"] == item["start"]
    item["editable"] = False
    assert client.post("/api/actions", json={"kind": "calendar_move", "payload": params}).status_code == 409
    new = preview(client, "calendar_new", {k: item[k] for k in ("title", "calendar_id", "start", "end")})
    client.patch("/api/settings", json={"calendar_link": False})
    assert approve(client, new)["state"] == "failed"


def test_mac_uses_allowlist_and_never_sends_mail(client, db, monkeypatch):
    monkeypatch.setattr(mac.sys, "platform", "darwin")
    read = AsyncMock(return_value="请确认下周邀请\n测试用户\n周五开会".encode())
    monkeypatch.setattr(mac, "run", read)
    for kind in ("app", "shortcut"):
        assert (
            client.post("/api/actions", json={"kind": kind, "payload": {"name": "not-allowed"}}).status_code
            == 403
        )
    card = preview(client, "mail", {})
    read.assert_not_awaited()
    result = approve(client, card)
    assert result["result"]["category"] == "日程" and "周五开会" in result["result"]["text"]
    assert "send " not in read.await_args[0][0][-1].lower()
    app = preview(client, "app", {"name": "备忘录"})
    assert approve(client, app)["state"] == "done"
    assert read.await_args[0][0] == ["/usr/bin/open", "-b", "com.apple.Notes"]


def test_eml_plain_text_and_html_classification():
    item = EmailMessage()
    item["Subject"] = "项目，请确认"
    item["From"] = "test@example.test"
    item.set_content('<p>请回复</p><img src="https://example.test/invisible.png">', subtype="html")
    data = documents.extract("test.eml", item.as_bytes())
    assert "待处理" in data["text"] and "请回复" in data["text"]
    assert "invisible" not in data["text"]


def test_calendar_handoff_no_silent_open_and_focus(client, db, llm):
    m = ask(client, "明天我有哪些会议？")
    assert m["meta"]["action"]["kind"] == "mac" and not db.rows("SELECT * FROM actions")
    db.configure(Settings(quiet_start="00:00", quiet_end="00:00"))
    at = now() + timedelta(minutes=1)
    for kind in ("关心", "提醒"):
        today.schedule(db, today.Reminder(title=kind, due=at, kind=kind))
    assert len(today.tick(db, at, meeting=True)) == 1
    assert db.row("SELECT * FROM notices")["kind"] == "提醒"
    assert len(today.tick(db, at, meeting=False)) == 1
