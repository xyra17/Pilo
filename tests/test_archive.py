from datetime import date, timedelta

from pilo.growth import maintain_reviews, summarize
from pilo.memory import Memo, Memory
from pilo.store import Settings, now, stamp
from pilo.today import TZ


def test_backdated_milestones_and_multi_year_archive(db, client):
    current = now().astimezone(TZ).date()
    old = date(current.year - 3, 4, 20)
    mid = date(current.year - 2, 1, 1)
    memory = Memory(db)
    first = memory.save(Memo(kind="经历", content="第一次独自去海边", occurred=old))
    memory.save(Memo(kind="决定", content="决定在新城市定居", occurred=mid))
    assert not summarize(db, "日", current)
    assert maintain_reviews(db, current) == 2
    assert maintain_reviews(db, current) == 0
    reports = client.get("/api/reviews?period=年").json()
    assert len(reports) == 2
    assert reports[0]["body"]["moments"][0]["content"] == "决定在新城市定居"
    assert reports[1]["body"]["moments"] == [{"id": first, "content": "第一次独自去海边", "date": str(old)}]
    assert not client.get("/api/reviews?period=年&offset=2").json()
    assert client.delete("/api/reviews/" + reports[1]["id"]).status_code == 200
    assert maintain_reviews(db, current) == 0
    assert len(client.get("/api/reviews?period=年").json()) == 1
    assert client.post("/api/reviews", json={"period": "年", "day": str(old)}).status_code == 200
    memory.forget(first)
    assert "独自去海边" not in client.get("/api/growth").text


def test_catch_up_after_sleep_respects_learning_switch_and_days_without_data(db, client):
    today = now().astimezone(TZ).date()
    two_days_ago = today - timedelta(days=2)
    Memory(db).save(Memo(kind="经历", content="练习自由泳", occurred=two_days_ago))
    db.configure(Settings(learning=False))
    assert not maintain_reviews(db, today)
    db.configure(Settings())
    assert maintain_reviews(db, today) >= 1
    daily = client.get("/api/reviews?period=日").json()
    assert len(daily) == 1 and daily[0]["body"]["moments"][0]["date"] == str(two_days_ago)
    assert client.post("/api/reviews", json={"period": "年", "day": "9999-12-31"}).status_code == 422


def test_expiration_and_revisions_remove_derived_recaps(db, client):
    mem = Memory(db)
    first = mem.save(Memo(kind="心情", content="这一刻有点紧张", expires=now() + timedelta(hours=1)))
    assert summarize(db, "月")
    db.run("UPDATE memories SET expires=? WHERE id=?", stamp(now() - timedelta(seconds=5)), first)
    assert not client.get("/api/growth").json()["reports"]
    assert not db.rows("SELECT * FROM reviews")
    key = mem.save(Memo(kind="经历", content="上一次旅行结识朋友"))
    assert summarize(db, "月")
    key2 = mem.save(Memo(kind="经历", content="旅行途中遇到了老朋友", replaces=key))
    assert not db.rows("SELECT * FROM reviews")
    assert summarize(db, "月")["moments"][0]["id"] == key2
    mem.restore(key)
    assert not db.rows("SELECT * FROM reviews")
