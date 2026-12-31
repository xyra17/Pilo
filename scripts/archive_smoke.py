"""Rehearse three full calendar years of chats with synthetic data in disposable stores."""

from __future__ import annotations

import json
import secrets
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pilo import backup, growth, recap
from pilo.memory import Memo, Memory
from pilo.store import Settings, Store, encode, now, stamp, uid
from pilo.today import TZ

ROUNDS = 12
MARKER = "白鲸旅行册"
META = {
    "model": "offline-fixture",
    "mode": "自动",
    "mood": "平静",
    "used": [],
    "files": [],
    "candidates": [],
    "usage": {"input": 90, "output": 36, "seconds": 0.2, "cost": 0},
}


def populate(store, start, end):
    origins = {}
    with store.db(write=True) as db:
        for day_index in range((end - start).days):
            day = start + timedelta(days=day_index)
            dt = datetime.combine(day, time(10), tzinfo=TZ)
            thread = uid()
            db.execute(
                "INSERT INTO threads(id,title,created,updated) VALUES(?,?,?,?)",
                (thread, f"{day} 的日常", stamp(dt), stamp(dt + timedelta(minutes=ROUNDS - 1))),
            )
            for i in range(ROUNDS):
                tid = uid()
                q = f"这是 {day} 第 {i + 1} 件事，我们一起看看本周运动和读书的安排吧。"
                if day == start and i == 5:
                    q += f"也请给《{MARKER}》留一点时间。"
                t = stamp(dt + timedelta(minutes=i))
                feedback = i == ROUNDS - 1
                db.execute(
                    "INSERT INTO turns(id,thread,question,answer,created,meta,rating,feedback) VALUES(?,?,?,?,?,?,?,?)",
                    (
                        tid,
                        thread,
                        q,
                        "今天先选一个最容易开始的小目标。晚饭后散步十分钟，再翻几页喜欢的书怎么样？",
                        t,
                        encode(META | {"context_turns": i}),
                        -1 if feedback else 0,
                        "请再简短一点" if feedback else "",
                    ),
                )
                if feedback:
                    db.execute(
                        "INSERT INTO events(kind,ref,summary,at) VALUES('反馈',?,'已记录建议',?)", (tid, t)
                    )
                if day.month == day.day == 1 and i == 5:
                    origins[day.year] = (day, tid, thread)
    memories = {}
    for year, (day, tid, _) in origins.items():
        memories[year] = Memory(store).save(
            Memo(kind="经历", content=f"{year} 年元旦一起整理了旅行照片。", occurred=day, origin=tid)
        )
    return origins[start.year][2], memories


def count(store, table):
    return store.row(f"SELECT COUNT(*) AS n FROM {table}")["n"]


def check_summaries(path):
    db = Store(path)
    thread = uid()
    for i in range(110):
        question = {93: "不要记住这句话", 94: "这是测试验证码"}.get(i, f"一起整理第 {i} 张照片")
        db.add_turn(thread, uid(), question, "好的。", META)
    row = db.row("SELECT summary,summary_count FROM threads WHERE id=?", thread)
    assert row["summary_count"] == 110 - 12 - 2
    assert json.loads(row["summary"]) == [
        f"一起整理第 {i} 张照片" for i in (88, 89, 90, 91, 92, 95, 96, 97)
    ]


def run(root):
    today = now().astimezone(TZ).date()
    start, end = date(today.year - 3, 1, 1), date(today.year, 1, 1)
    days = (end - start).days
    store = Store(root / "source.db")
    store.configure(Settings(semantic=False))
    key, memories = populate(store, start, end)
    t = monotonic()
    assert [r["id"] for r in store.threads(MARKER)] == [key]
    search = monotonic() - t
    assert len(store.threads()) == days
    t = monotonic()
    assert growth.maintain_reviews(store, today) >= 3
    assert growth.maintain_reviews(store, today) == 0
    assert count(store, "outcomes") == days
    reports = growth.report_list(store, "年")
    assert len(reports) == 3
    for year, report in zip(reversed(memories), reports, strict=True):
        n = (date(year + 1, 1, 1) - date(year, 1, 1)).days
        assert report["body"]["turns"] == n * ROUNDS and report["body"]["negative"] == n
        assert report["body"]["moments"][0]["id"] == memories[year]
        assert len(report["evidence"]) == n + 1
    assert key in reports[-1]["evidence"]
    _, answer = recap.lookup(store, "去年我有哪些变化？")
    assert f"{today.year - 1} 年元旦" in answer and f"{start.year} 年元旦" not in answer
    review = monotonic() - t
    t = monotonic()
    password = secrets.token_urlsafe(30)
    archived = backup.create(store, password)
    decoded = backup.unpack(archived, password)
    backup.verify(decoded)
    path = root / "restored.db"
    recovery = backup.apply(Store(path), decoded, password)
    assert (root / "recovery" / recovery).is_file()
    restored = Store(path)
    assert restored.row("PRAGMA integrity_check")["integrity_check"] == "ok"
    assert not restored.rows("PRAGMA foreign_key_check")
    assert count(restored, "turns") == ROUNDS * days
    assert count(restored, "outcomes") == days
    assert growth.report_list(restored, "年") == reports
    assert restored.threads(MARKER) == store.threads(MARKER)
    migration = monotonic() - t
    restored.remove_thread(key)
    assert not restored.threads(MARKER) and not restored.turns(key)
    assert count(restored, "outcomes") == days - 1
    assert len(growth.report_list(restored, "年")) == 2
    first = memories[start.year]
    assert restored.row("SELECT source,origin FROM memories WHERE id=?", first) == {
        "source": "已删除的对话",
        "origin": "",
    }
    Memory(restored).forget(first)
    growth.maintain_reviews(restored, today)
    revised = growth.report_list(restored, "年")
    assert len(revised) == 3 and not revised[-1]["body"]["moments"]
    assert revised[-1]["body"]["turns"] == reports[-1]["body"]["turns"] - ROUNDS
    assert key not in revised[-1]["evidence"] and f"m:{first}" not in revised[-1]["evidence"]
    assert f"{start.year} 年元旦" not in encode(revised)
    assert not restored.rows("PRAGMA foreign_key_check")
    check_summaries(root / "long.db")
    print(
        f"PASS {start.year}–{end.year - 1}, {days} threads, {days * ROUNDS} turns, {days} feedback events, 3 annual recaps"
    )
    print(
        f"Search {search:.3f}s, review and catch-up {review:.3f}s, encrypted migration {migration:.3f}s ({len(archived):,} bytes)"
    )
    print("PASS deletion, forgetting, rebuilt recaps, referential integrity and 110-turn excerpt rotation")


if __name__ == "__main__":
    with TemporaryDirectory(prefix="pilo-archive-") as folder:
        run(Path(folder))
