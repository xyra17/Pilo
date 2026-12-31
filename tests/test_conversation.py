import json
import sqlite3
from datetime import timedelta
from unittest.mock import AsyncMock

import httpx
import pytest
from conftest import ask

from pilo import memory, models
from pilo.memory import Memo, Memory
from pilo.store import Settings, Store, now, stamp

PREF = "以后给领导看的汇报先说结论"


def test_original_db_and_avatar_migration(tmp_path):
    path = tmp_path / "original.db"
    with sqlite3.connect(path) as db:
        db.executescript(
            "CREATE TABLE memories(id INTEGER PRIMARY KEY AUTOINCREMENT, scope TEXT NOT NULL,content TEXT NOT NULL, UNIQUE(scope,content));INSERT INTO memories(scope,content) VALUES('领导汇报','先说结论');"
        )
    store = Store(path)
    assert store.settings().avatar == "ink"
    config = store.settings()
    config.avatar = "reading"
    store.configure(config)
    reopened = Store(path)
    assert reopened.settings().avatar == "reading"
    assert Memory(reopened).recall("向领导汇报项目")[0]["content"] == "先说结论"
    assert path.stat().st_mode & 0o777 == 0o600


def test_chat_stream_persists_and_regenerates_latest(client, db, llm):
    a = ask(client, "来聊一个项目")
    b = ask(client, "第二个问题", thread=a["thread"])
    assert llm[1][0][1]["content"] == "来聊一个项目"
    assert client.get("/api/threads", params={"q": "第二个"}).json()[0]["id"] == a["thread"]
    r = client.post(
        "/api/stream", json={"message": a["question"], "thread": a["thread"], "replace": a["id"]}
    )
    assert r.status_code == 409
    c = ask(client, b["question"], thread=b["thread"], replace=b["id"])
    assert len(db.turns(a["thread"])) == 2 and db.turns(a["thread"])[-1]["id"] == c["id"]
    assert not db.row("SELECT id FROM turns WHERE id=?", b["id"])
    assert len(llm[2][0]) == 4
    assert (
        client.patch(
            "/api/threads/" + a["thread"], json={"title": "临时的标题", "pinned": True}
        ).status_code
        == 200
    )
    assert client.get("/api/threads").json()[0]["pinned"] == 1
    assert client.delete("/api/threads/" + a["thread"]).status_code == 200
    assert not db.threads() and not db.turns(a["thread"])
    assert client.post("/api/stream", json={"message": "再试", "thread": a["thread"]}).status_code == 404


def test_search_locates_latest_matching_turn_but_does_not_return_its_text(client, db, llm):
    first = ask(client, "去海边捡贝壳")
    last = ask(client, "去海边的第二天", thread=first["thread"])
    ask(client, "路上看到一只猫", thread=first["thread"])
    db.run("UPDATE turns SET answer='想带一本散文集' WHERE id=?", first["id"])
    db.run("UPDATE threads SET title='夏日旅行' WHERE id=?", first["thread"])
    for q, match in (("海边", last["id"]), ("散文集", first["id"]), ("夏日旅行", None)):
        hits = client.get("/api/threads", params={"q": q}).json()
        assert len(hits) == 1 and hits[0]["match_turn"] == match
        assert "散文集" not in str(hits) and "捡贝壳" not in str(hits)
    assert "match_turn" not in db.threads()[0]


def test_failed_model_cannot_persist_or_claim_success(client, db, monkeypatch):
    async def fail(*args):
        yield "半句"
        raise httpx.ReadTimeout("error")

    monkeypatch.setattr(models, "completion", fail)
    lines = client.post("/api/stream", json={"message": "给我整理一件事"}).text.splitlines()
    assert json.loads(lines[-1])["event"] == "error"
    assert not db.threads() and not db.rows("SELECT * FROM usage")


def test_private_never_reads_or_writes_personal_records(client, db, llm, monkeypatch):
    db.configure(Settings(nickname="秘密名字", about="未公开的自述", style="个人风格", model="qwen3:14b"))
    Memory(db).save(Memo(content=PREF, scope="领导汇报"))

    def snapshot():
        with db.db() as conn:
            return tuple(conn.iterdump())

    old = snapshot()
    no = AsyncMock(side_effect=AssertionError("temporary chat must not embed"))
    monkeypatch.setattr(memory, "embed", no)
    a = ask(client, "给我写一个领导汇报", temporary=True)
    b = ask(
        client,
        "继续帮我想一想",
        temporary=True,
        history=[{"question": a["question"], "answer": a["answer"]}],
    )
    c = ask(client, "请记住，以后叫我黑眼镜", temporary=True)
    assert a["thread"] is None and not a["meta"]["used"] and not c["meta"]["candidates"]
    assert b["meta"]["skill"] is None and a["question"] == llm[-1][0][1]["content"]
    system = llm[-1][0][0]["content"]
    assert all(x not in system for x in ["秘密名字", "未公开的自述", "个人风格", PREF])
    assert "临时" in system and old == snapshot()
    no.assert_not_awaited()
    assert (
        client.post(
            "/api/stream", json={"message": "测试", "temporary": True, "thread": "b" * 32}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/stream", json={"message": "测试", "temporary": True, "model": "cloud:abc", "share": True}
        ).status_code
        == 403
    )


def test_no_cloud_without_opt_in_or_per_turn_consent(client, db, llm, monkeypatch):
    for k, v in {
        "CLOUD_KEY": "not-a-key",
        "CLOUD_ID": "cloud:test",
        "CLOUD_MODEL": "test",
        "CLOUD_URL": "https://example.test/v1",
    }.items():
        monkeypatch.setattr(models, k, v)
    body = {"message": "工作总结", "model": "cloud:test"}
    assert client.post("/api/stream", json={**body, "share": True}).status_code == 403
    db.configure(Settings(cloud=True, nickname="本机昵称"))
    assert client.post("/api/stream", json=body).status_code == 403
    ask(client, **body, share=True)
    assert "本机昵称" not in llm[0][0][0]["content"] and llm[0][1] == "cloud:test"
    assert len(llm) == 1


def test_preference_scope_expiry_edit_restore_and_delete(client, db, llm):
    db.configure(Settings(semantic=False, nickname="家人昵称", about="私人资料"))
    a = ask(client, "请记住，" + PREF + "。这次不用列风险。")
    assert not llm and len(a["meta"]["candidates"]) == 1
    assert not client.get("/api/memories").json()
    payload = {**a["meta"]["candidates"][0], "origin": a["id"]}
    first = client.post("/api/memories", json=payload).json()[0]
    assert first["subject"] == "汇报开头"
    assert ask(client, "帮我写明天的领导汇报")["meta"]["used"] == [first["id"]]
    assert "家人昵称" not in llm[-1][0][0]["content"]
    for msg in ["跑步很开心", "给客户写汇报", "日记怎么写", "这次给领导的汇报按时间顺序写"]:
        assert not ask(client, msg)["meta"]["used"]
        assert PREF not in llm[-1][0][0]["content"]
    other = {**payload, "content": "以后给领导看的汇报先说背景"}
    conflict = client.post("/api/memories", json=other)
    assert conflict.status_code == 409 and conflict.json()["detail"]["conflict"]["id"] == first["id"]
    saved = client.post("/api/memories", json={**other, "replaces": first["id"], "expected_rev": 1}).json()
    assert saved[0]["rev"] == 2 and not saved[1]["enabled"]
    assert ask(client, "给领导做汇报")["meta"]["used"] == [saved[0]["id"]]
    assert client.post(f"/api/memories/{first['id']}/restore").status_code == 200
    assert ask(client, "给领导做汇报")["meta"]["used"] == [first["id"]]
    assert client.delete("/api/threads/" + a["thread"]).status_code == 200
    assert db.row("SELECT * FROM memories WHERE id=?", first["id"])["origin"] == ""
    db.run("UPDATE memories SET expires=?", stamp(now() - timedelta(hours=1)))
    assert not ask(client, "给领导做汇报")["meta"]["used"]
    assert client.post(f"/api/memories/{first['id']}/restore").status_code == 409
    assert client.delete(f"/api/memories/{first['id']}").status_code == 200


def test_embed_cache_and_scope_before_semantics(client, db, llm, monkeypatch):
    engine = Memory(db)
    a = engine.save(Memo(content="周末常去游泳池", scope="运动", kind="事实"))
    engine.save(Memo(content=PREF, scope="领导汇报"))
    calls = []

    async def encode(texts):
        calls.append(texts)
        return [[0.9, 0.1]] * len(texts)

    monkeypatch.setattr(memory, "embed", encode)
    assert ask(client, "准备去运动")["meta"]["used"] == [a]
    assert ask(client, "准备去运动")["meta"]["used"] == [a]
    assert len(calls[0]) == 2 and len(calls[1]) == 1 and all(PREF not in texts for texts in calls)
    engine.forget(a)
    assert not db.rows("SELECT * FROM vectors")


def test_mood_and_explicit_task_after_venting(client, db, llm):
    a = ask(client, "今天有点累，先听我说，不要给建议")
    assert a["meta"]["mood"] == "倾听"
    b = ask(client, "明天九点提醒我复查这份汇报", thread=a["thread"])
    assert b["meta"]["reminder"] and not db.rows("SELECT * FROM reminders")
    assert not ask(client, "明早九点提醒我去办公室", temporary=True)["meta"]["reminder"]


def test_attachment_held_for_one_turn_only(client, db, llm):
    secret = "不存储这个附件原文_5678"
    a = ask(client, "摘要", files=[{"name": "资料.txt", "text": secret}])
    assert secret in llm[0][0][0]["content"]
    assert secret not in str(db.turns(a["thread"]))
    ask(client, "换个话题", thread=a["thread"])
    assert secret not in str(llm[-1])


def test_ambient_untrusted_client_blocked(client, db):
    assert client.get("/api/settings", headers={"Host": "pilo.example.org"}).status_code == 403
    assert client.get("/api/settings", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert (
        client.patch("/api/settings", headers={"X-Pilo": ""}, json={"avatar": "cloud"}).status_code == 403
    )
    assert client.patch("/api/settings", json={"avatar": "none"}).status_code == 422
    assert client.get("/api/settings").json()["avatar"] == "ink"
    assert client.patch("/api/settings", json={"avatar": "reading"}).json()["avatar"] == "reading"
    assert client.get("/api/desktop/state").json() == {
        "state": "idle",
        "avatar": "reading",
        "unread": False,
    }
    assert (
        client.post("/api/desktop/state", json={"state": "thinking", "text": "绝不能传的正文"}).status_code
        == 422
    )


@pytest.mark.parametrize(
    "message,kind,scope,limited",
    [
        ("请记住，我的猫叫蓝莓。", "事实", "生活", False),
        ("记住，我戴黑框眼镜。", "事实", "通用", False),
        ("记住，小蒙是我的朋友。", "关系", "关系", False),
        ("请记住，今天我第一次独立完成了项目。", "经历", "工作", False),
        ("请记住，昨天看完展览让我感到很轻松。", "心情", "通用", True),
        ("请记住，我决定学习木工。", "决定", "学习", False),
        ("请记住，最近我正在寻找新工作。", "事实", "工作", True),
    ],
)
def test_reviewable_kind_draft(client, db, llm, message, kind, scope, limited):
    row = ask(client, message)
    item = row["meta"]["candidates"][0]
    assert item["kind"] == kind and item["scope"] == scope
    assert bool(item.get("expires")) == limited
    assert not db.rows("SELECT * FROM memories") and not llm
    confirmed = client.post("/api/memories", json={**item, "origin": row["id"]})
    assert confirmed.status_code == 200 and confirmed.json()[0]["kind"] == kind


def test_new_work_time_replaces_previous_only_after_confirmation(client, db, llm):
    old = ask(client, "我喜欢晚上工作。")["meta"]["candidates"][0]
    new = ask(client, "我现在更喜欢早上处理重要任务。")["meta"]["candidates"][0]
    assert old["subject"] == new["subject"] == "工作时段"
    ident = client.post("/api/memories", json=old).json()[0]["id"]
    assert client.post("/api/memories", json=new).status_code == 409
    active = client.post("/api/memories", json={**new, "replaces": ident, "expected_rev": 1}).json()
    assert active[0]["rev"] == 2 and not active[1]["enabled"]


def test_excerpts_and_public_draft_separation(client, db, llm):
    a = ask(client, "我家里有一箱从来没告诉过别人的紫色橘子")
    for i in range(13):
        a = ask(client, "同一段对话，接着聊 " + str(i), thread=a["thread"])
    assert "紫色橘子" in str(llm[-1][0])
    assert a["meta"]["compact_context"]
    b = ask(client, "帮我给客户写一封邮件，说明明天下午的安排", thread=a["thread"])
    assert "紫色橘子" not in str(llm[-1][0])
    assert not b["meta"]["compact_context"] and b["meta"]["context_turns"] == 0
    assert client.delete("/api/threads/" + a["thread"]).status_code == 200
    assert not db.rows("SELECT * FROM threads")


def test_general_pet_query_even_without_vector_service(client, db, llm):
    db.configure(Settings(semantic=False))
    cat = Memory(db).save(Memo(content="我的猫叫蓝莓", scope="生活", kind="事实"))
    assert ask(client, "我养的宠物叫什么？")["meta"]["used"] == [cat]
    assert not ask(client, "给领导做汇报")["meta"]["used"]


def test_ink_poses_and_privacy_limited_desktop(client):
    check = client.get("/api/health").json()
    assert check["app"] == "pilo.personal" and check["version"] == "2.3"
    assert client.get("/api/desktop/badges").json() == []
    for state, expected in (("thinking", "ink-read"), ("listening", "ink-listen"), ("idle", "ink")):
        assert client.post("/api/desktop/state", json={"state": state}).status_code == 200
        assert client.get("/api/desktop/state").json() == {
            "state": state,
            "avatar": expected,
            "unread": False,
        }
    client.patch("/api/settings", json={"ink_pose": "倾听"})
    client.post("/api/desktop/state", json={"state": "working"})
    assert client.get("/api/desktop/state").json()["avatar"] == "ink-listen"
    assert client.patch("/api/settings", json={"ink_pose": "不在列表"}).status_code == 422
    client.patch("/api/settings", json={"avatar": "scarf"})
    assert client.get("/api/desktop/state").json()["avatar"] == "scarf"


def test_explicit_context_refusal_omits_history_and_unrecorded_turn_is_ephemeral(client, db, llm):
    db.configure(Settings(nickname="这是真实姓名", about="未授权自述", semantic=False))
    a = ask(client, "这里是独特的往事")
    db.run("UPDATE threads SET summary=? WHERE id=?", json.dumps(["秘密的早期摘要"]), a["thread"])
    item = ask(client, "不用查以前的记忆，今天想听一个故事", thread=a["thread"])
    assert item["meta"]["context_excluded"] and not item["meta"]["context_turns"]
    assert all(
        x not in str(llm[-1]) for x in ("这是真实姓名", "未授权自述", "独特的往事", "秘密的早期摘要")
    )
    before = (db.threads(), db.rows("SELECT * FROM usage"), db.rows("SELECT * FROM turns"))
    direct = ask(client, "这条消息不要保存。帮我想个办法。", thread=a["thread"])
    assert direct["thread"] is None and direct["meta"]["transient"]
    assert before == (db.threads(), db.rows("SELECT * FROM usage"), db.rows("SELECT * FROM turns"))
    normal = ask(client, "我读到“今天的对话不要保存”这句话", thread=a["thread"])
    assert normal["thread"] == a["thread"] and not normal["meta"]["transient"]


@pytest.mark.parametrize("question", ["看看我今天有哪些提醒", "查看我的目标进度"])
def test_current_message_only_does_not_query_personal_tools(client, db, llm, question, monkeypatch):
    t = stamp()
    db.run(
        "INSERT INTO reminders(id,title,due,period,kind,created) VALUES('r','旅程笔记',?,'一次','提醒',?)",
        t,
        t,
    )
    db.run("INSERT INTO goals VALUES('g','旅程笔记','生活','','',10,?,?)", t, t)
    normal = ask(client, question)
    assert "旅程笔记" in normal["answer"] and normal["meta"]["action"]["kind"] == "today"
    monkeypatch.setattr(db, "turns", lambda *_: pytest.fail("history was loaded"))
    isolated = ask(client, "只看这条，" + question, thread=normal["thread"])
    assert isolated["meta"]["context_excluded"] and isolated["meta"]["action"] is None
    assert "旅程笔记" not in str(llm) and "旅程笔记" not in isolated["answer"]
    assert len(llm) == 1 and len(llm[0][0]) == 2


def test_first_paint_has_saved_look_without_any_profile_data(client, db):
    from pilo.app import DIST

    if not (DIST / "index.html").exists():
        pytest.skip("Run npm run build for rendered homepage tests")
    db.configure(
        Settings(
            nickname="私人昵称",
            about='</head><div id="private">不公开</div>',
            style="私有提示",
            ink_pose="阅读",
        )
    )
    html = client.get("/").text
    assert "pilo-appearance" in html and "/art/pilo-ink-read.webp" in html
    assert not any(private in html for private in ("私人昵称", "不公开", "私有提示"))
