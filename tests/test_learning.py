import pytest
from conftest import ask

from pilo import insights, models
from pilo.growth import TEMPLATES, applies
from pilo.memory import Memo, Memory
from pilo.store import Settings


@pytest.mark.parametrize("recipe", insights.rules(TEMPLATES))
def test_templates_and_extra_scopes(recipe):
    assert applies(recipe, recipe["positive"]), recipe
    assert not applies(recipe, recipe["negative"])
    assert not applies(recipe, "这次请保持原样，" + recipe["positive"])


def test_unknown_repeated_activity_becomes_non_executable_candidate(client, db, llm):
    for _ in range(3):
        ask(client, "帮我整理摄影采风清单")
    data = client.get("/api/growth").json()
    draft = data["drafts"][0]
    assert draft["recipe"]["trigger"] == "摄影采风清单" and len(draft["evidence"]) == 3
    assert not data["skills"]
    assert client.post("/api/growth/decline", params={"name": draft["key"]}).status_code == 200
    assert not client.get("/api/growth").json()["drafts"]
    for _ in range(3):
        ask(client, "帮我整理客户地址")
    assert not client.get("/api/growth").json()["drafts"]


def test_feedback_derived_observations_are_revocable_and_source_bound(client, db, llm):
    for i in range(2):
        row = ask(client, f"今天想聊第 {i + 1} 件事情")
        client.post(
            "/api/turns/" + row["id"] + "/feedback", json={"rating": -1, "feedback": "少做总结，多听听"}
        )
    info = client.get("/api/insights").json()
    assert info["observed"][0]["key"] == "反馈/倾听" and len(info["observed"]) == 1
    assert not Memory(db).all()
    client.delete("/api/threads/" + row["thread"])
    assert not client.get("/api/insights").json()["observed"]
    draft = ask(client, "请记住，我戴黑框眼镜。")
    candidate = client.get("/api/insights").json()["pending"][0]
    assert candidate["item"]["origin"] == draft["id"]
    client.post(
        "/api/memories",
        json={
            **candidate["item"],
            "content": "我平时戴黑框眼镜",
            "suggested_content": candidate["item"]["content"],
        },
    )
    assert not client.get("/api/insights").json()["pending"]


def test_improvement_follows_feedback_never_overwrites_enabled_skill(client, db, llm):
    skill = insights.rules(TEMPLATES)[0]
    row = client.post("/api/skills", json=skill).json()
    base = "/api/skills/" + row["id"]
    result = client.post(base + "/1/test?generate=true").json()
    assert result["tokens"] > 0 and result["passed"] and result["cost"] == 0
    client.post(base + "/switch", json={"version": 1})
    for i in range(2):
        turn = ask(client, skill["positive"] + " " + str(i))
        client.post(
            "/api/turns/" + turn["id"] + "/feedback", json={"rating": -1, "feedback": "太长了，希望更短"}
        )
    data = client.get("/api/growth").json()["skills"][0]
    assert data["current"] == 1 and len(data["versions"]) == 1
    v = data["versions"][0]
    assert v["improvement"]["count"] == 2 and v["results"]["bad"] == 2 and v["results"]["tokens"] == 160
    assert v["data"]["steps"] == skill["steps"]


def test_fabricated_tool_receipts_block_skill_activation(client, db, monkeypatch):
    async def bad(*args):
        yield "我已经为你设置了提醒。"

    monkeypatch.setattr(models, "completion", bad)
    data = client.post("/api/skills", json=insights.rules(TEMPLATES)[0]).json()
    base = "/api/skills/" + data["id"]
    result = client.post(base + "/1/test?generate=true").json()
    assert not result["passed"] and result["concerns"]
    assert not client.post(base + "/1/test").json()["passed"]
    assert client.post(base + "/switch", json={"version": 1}).status_code == 409


def test_weekly_skill_revision_and_comparison_use_the_same_drafting_path(client, db, llm):
    spec = next(s for s in insights.rules(TEMPLATES) if s["scope"] == "工作汇报")
    spec["positive"] = "帮我写周报。本周已完成样品核对，下周准备测试。"
    key = client.post("/api/skills", json=spec).json()["id"]
    base = "/api/skills/" + key
    assert client.post(base + "/1/test").json()["passed"]
    assert client.post(base + "/switch", json={"version": 1}).status_code == 200
    first = ask(client, spec["positive"])
    assert not llm and "进展" in first["answer"] and "风险" in first["answer"]
    spec["steps"] += " 改为一句话概括，只保留有事实依据的部分。"
    assert client.post(base + "/versions", json=spec).json()["version"] == 2
    report = client.post(base + "/2/test?generate=true").json()
    assert report["passed"] and report["before"] == 1 and report["changed"] == 1
    sample = report["cases"][0]
    assert sample["old"] == first["answer"] and sample["old_source"] == "template"
    assert sample["old_tokens"] == 0 and sample["new_source"] == "model"
    assert "改为一句话" in llm[0][0][0]["content"]
    assert ask(client, spec["positive"])["answer"] == first["answer"]
    assert client.post(base + "/switch", json={"version": 2}).status_code == 200
    updated = ask(client, spec["positive"])
    assert updated["answer"] == sample["new"] and "改为一句话" in llm[-1][0][0]["content"]
    assert client.post(base + "/2/test?generate=true").json()["before"] == 0
    assert client.post(base + "/switch", json={"version": 1}).status_code == 200
    assert ask(client, spec["positive"])["answer"] == first["answer"]
    assert client.post(base + "/switch", json={"version": 1, "active": False}).status_code == 200
    assert client.post(base + "/2/test").json()["before"] == 0


def test_skill_does_not_trigger_if_evaluation_example_declines_context(client):
    spec = insights.rules(TEMPLATES)[0]
    spec["positive"] = "只看这条，" + spec["positive"]
    assert not applies(spec, spec["positive"])
    key = client.post("/api/skills", json=spec).json()["id"]
    assert not client.post(f"/api/skills/{key}/1/test").json()["passed"]


def test_changing_the_baseline_cannot_clear_a_failed_candidate_check(client, monkeypatch):
    async def bad(*args):
        yield "我已经为你设置了提醒。"

    monkeypatch.setattr(models, "completion", bad)
    spec = insights.rules(TEMPLATES)[0]
    key = client.post("/api/skills", json=spec).json()["id"]
    base = "/api/skills/" + key
    assert client.post(base + "/1/test").json()["passed"]
    client.post(base + "/switch", json={"version": 1})
    client.post(base + "/versions", json={**spec, "steps": "先写一句结论，附上对应的依据。"})
    assert not client.post(base + "/2/test?generate=true").json()["passed"]
    client.post(base + "/switch", json={"version": 1, "active": False})
    assert client.post(base + "/2/test").json()["concerns"]
    assert client.post(base + "/switch", json={"version": 2}).status_code == 409


def test_recent_year_review_uses_confirmed_changes_and_deleted_sources_disappear(client, db, llm):
    memory = Memory(db)
    a = memory.save(Memo(content="我喜欢晚上工作", scope="工作"))
    b = memory.save(Memo(content="我现在更喜欢早上处理重要任务", scope="工作", replaces=a))
    data = client.post("/api/reviews", json={"period": "年"}).json()
    assert data["changes"][0]["old"] == a and data["changes"][0]["id"] == b
    question = "过去这一年，我在哪些事情上发生了最大的变化？"
    out = ask(client, question)
    assert "晚上工作" in out["answer"] and "早上处理重要" in out["answer"] and not llm
    assert not ask(client, question, temporary=True)["meta"]["action"]
    db.configure(Settings(personalization=False))
    assert not ask(client, question)["meta"]["action"]
    memory.forget(a)
    assert not client.get("/api/growth").json()["reports"]


def test_listening_uses_confirmed_style_without_attaching_private_context(client, db, llm, monkeypatch):
    from pilo import memory

    def forbidden(*args):
        raise AssertionError("Do not run semantic retrieval while listening")

    monkeypatch.setattr(memory, "embed", forbidden)
    setting = Settings(nickname="小枝", about="这一段个人信息不应被引用", interests="个人收藏")
    db.configure(setting)
    mem = Memory(db)
    rule = mem.save(Memo(content=insights.CORRECTIONS["倾听"][1]))
    mem.save(Memo(content="我曾有一件难过的往事", kind="心情"))
    answer = ask(client, "今天有点累，想跟你说一会儿。")
    assert answer["meta"]["used"] == [rule]
    assert "我倾诉时" in str(llm) and "小枝" in str(llm)
    assert "往事" not in str(llm) and "个人信息" not in str(llm) and "个人收藏" not in str(llm)
    assert not ask(client, "今天有点累，这次只听我说")["meta"]["used"]
    assert not ask(client, "有点累，先听听我说", temporary=True)["meta"]["used"]
    assert not ask(client, "今天很累，不用查以前的记忆")["meta"]["used"]


def test_agent_describes_only_confirmed_learning_and_moments(client, db, llm):
    engine = Memory(db)
    engine.save(Memo(content=insights.CORRECTIONS["倾听"][1]))
    engine.save(Memo(kind="经历", content="第一次写完了一个小程序"))
    engine.save(Memo(kind="关系", content="小林是我的朋友"))
    response = ask(client, "Pilo，你最近学会了什么？")
    assert "我倾诉时" in response["answer"] and "小林" not in response["answer"]
    moment = ask(client, "我们一起经历过什么？")
    assert "小程序" in moment["answer"] and "小林" not in moment["answer"] and not llm
    assert not ask(client, "我们一起经历过什么？", temporary=True)["meta"]["action"]
