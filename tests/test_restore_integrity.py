import json
from copy import deepcopy
from datetime import timedelta

import pytest
from conftest import ask
from fastapi import HTTPException

from pilo import backup
from pilo.growth import TEMPLATES, summarize
from pilo.memory import Memo, Memory
from pilo.store import now
from pilo.today import Reminder, schedule


def test_reject_corrupt_derived_fields_before_restore(db, client, llm):
    turn = ask(client, "周末的书单")
    m = Memory(db)
    first = m.save(Memo(content="我喜欢下午读书", origin=turn["id"]))
    m.save(Memo(content="我喜欢早上读书", replaces=first))
    spec = TEMPLATES["工作汇报"]
    skill = client.post(
        "/api/skills",
        json=dict(
            zip(("name", "trigger", "steps", "positive", "negative"), spec, strict=True), scope="工作汇报"
        ),
    ).json()
    key = "/api/skills/" + skill["id"]
    assert client.post(key + "/1/test").json()["passed"]
    client.post(key + "/switch", json={"version": 1})
    assert summarize(db, "年")
    schedule(db, Reminder(title="去散步", due=now() + timedelta(hours=2), period="每年"))
    with db.db() as conn:
        snapshot = backup.snapshot(conn)
    backup.verify(snapshot)
    for table, attr, bad in [
        ("threads", "summary", "[12]"),
        ("memories", "supersedes", first),
        ("memories", "origin", "dangling"),
        ("memories", "occurred", "2026-99-54"),
        ("skills", "current", 99),
        ("versions", "report", json.dumps({"passed": False, "cases": []})),
        ("reminders", "due", "2026-12-01"),
        ("reviews", "end", "2023-02-31"),
        ("turns", "meta", "{}"),
    ]:
        broken = deepcopy(snapshot)
        broken["tables"][table][0][attr] = bad
        with pytest.raises(HTTPException) as error:
            backup.verify(broken)
        assert error.value.status_code == 422
    assert db.threads()[0]["title"] == "周末的书单"
    assert not (db.path.parent / "recovery").exists()
