from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from pilo import app
from pilo.memory import Memory, Preference, propose

PREF = "以后给领导看的汇报先说结论"
ITEM = {"content": PREF, "scope": "领导汇报"}


def client(path):
    return TestClient(app.create_app(path), base_url="http://127.0.0.1:8765", headers={"X-Pilo": "1"})


@pytest.mark.parametrize("sep", ["。", "，", "；", "\n"])
def test_separate(sep):
    assert propose("请记住，" + PREF + sep + "这次不用列风险。") == [Preference(**ITEM)]


@pytest.mark.parametrize(
    "message",
    [
        "请记住，今天想早点睡",
        "请记住，密码是测试",
        "请翻译：以后用表格",
        "她说：“以后先说结论。”",
        "请记住，先说结论。别记这件事",
        "以后都这样吗？",
    ],
)
def test_skip(message):
    assert not propose(message)


def test_persistent_confirmation_and_model_context(tmp_path, monkeypatch):
    model = AsyncMock(return_value="一段示例")
    monkeypatch.setattr(app, "generate", model)
    path = tmp_path / "test.db"
    c = client(path)
    reply = c.post("/api/chat", json={"message": f"请记住，{PREF}。这次不用列风险。"}).json()
    assert "确认后" in reply["answer"]
    model.assert_not_called()
    assert reply["candidates"] == [ITEM]
    assert c.get("/api/memories").json() == []
    (item,) = c.post("/api/memories", json=ITEM).json()
    assert c.post("/api/memories", json=ITEM).json() == [item]
    c = client(path)
    for text, expected in [
        ("领导汇报怎么组织？", True),
        ("给客户汇报进度", False),
        ("今天跑步很开心，想聊聊", False),
        ("这次领导汇报按时间顺序", False),
        ("写一篇日记", False),
    ]:
        result = c.post("/api/chat", json={"message": text}).json()
        assert bool(result["used"]) == expected
        assert (PREF in model.await_args.args[0][0]["content"]) == expected
    assert c.delete(f"/api/memories/{item['id']}").json() == []
    assert not Memory(path).recall("领导汇报")


def test_task_with_preference_is_still_answered(tmp_path, monkeypatch):
    model = AsyncMock(return_value="先按时间整理要点。")
    monkeypatch.setattr(app, "generate", model)
    response = client(tmp_path / "a").post(
        "/api/chat", json={"message": f"请记住，{PREF}。帮我写一份提纲。"}
    )
    assert response.json()["candidates"] == [ITEM]
    assert "要点" in response.json()["answer"]
    model.assert_awaited_once()


@pytest.mark.parametrize("lead", ["只根据这条", "这条消息不要保存"])
def test_legacy_chat_respects_context_controls(tmp_path, monkeypatch, lead):
    model = AsyncMock(return_value="我在听。")
    monkeypatch.setattr(app, "generate", model)
    c = client(tmp_path / "legacy.db")
    c.patch("/api/settings", json={"nickname": "曾用名字", "about": "旧的背景资料"})
    c.post("/api/memories", json={"scope": "通用", "content": "我喜欢喝无糖咖啡"})
    reply = c.post(
        "/api/chat",
        json={"message": lead + "，我想聊聊天。", "history": [{"role": "user", "content": "上一轮的秘密"}]},
    )
    assert reply.status_code == 200
    assert not reply.json()["used"] and not reply.json()["candidates"]
    messages = model.await_args.args[0]
    assert len(messages) == 2 and all(
        word not in str(messages) for word in ("曾用名字", "旧的背景资料", "无糖咖啡", "上一轮的秘密")
    )


def test_local_boundary_and_validation(tmp_path):
    c = client(tmp_path / "test.db")
    assert c.post("/api/memories", headers={"Origin": "https://example.org"}, json=ITEM).status_code == 403
    assert c.post("/api/memories", json=dict(ITEM, content="我的密码")).status_code == 422
    assert c.post("/api/chat", json={"message": "  "}).status_code == 422
    assert (
        c.post(
            "/api/chat",
            json={"message": "你好", "history": [{"role": "system", "content": "hi"}]},
        ).status_code
        == 422
    )
    assert c.get("/api/memories").json() == []


def test_unavailable_model_never_claims_success(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "generate", AsyncMock(side_effect=httpx.ConnectError("offline")))
    c = client(tmp_path / "a")
    assert c.post("/api/chat", json={"message": "你好"}).status_code == 503
    assert c.get("/api/memories").json() == []
