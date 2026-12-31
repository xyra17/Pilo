import pytest
from conftest import ask

from pilo import grounding
from pilo.persona import mood


@pytest.mark.parametrize(
    "message,kind",
    [
        ("明天还有哪些提醒？", "today"),
        ("帮我看看这篇文章 https://example.org/post", "web"),
        ("想给客户写一封邮件，约下周见面", "email"),
        ("帮我写一条微信，祝他生日快乐", "wechat"),
        ("在 PlanPilot 添加一个任务：准备资料", "plan_add"),
        ("把 PlanPilot 的工作重新安排，先给我看预览", "plan_run"),
        ("请查一下 PlanPilot 中的资料", "plan"),
        ("请帮我新建一个目标：每周游泳两次", "goal"),
        ("帮我添加一个日历事件，明天下午三点", "calendar"),
        ("提醒我早点休息", "reminder"),
    ],
)
def test_direct_handoff_never_executes(client, db, llm, message, kind):
    row = ask(client, message)
    assert row["meta"]["action"]["kind"] == kind
    assert not db.rows("SELECT * FROM actions") and not db.rows("SELECT * FROM goals")
    private = ask(client, message, temporary=True)
    assert not private["meta"]["action"]


def test_last_answer_export_does_not_regenerate(client, db, llm):
    row = ask(client, "帮我写一段读书感想")
    item = ask(client, "把上一条导出成 Word 文档", thread=row["thread"])
    assert item["meta"]["action"]["from"] == "previous"
    assert item["meta"]["action"]["format"] == "Word"
    assert len(llm) == 1


def test_short_limited_draft_preserves_facts_and_audits_source(client, db, llm):
    msg = "请给领导写一份周报开头。唯一已知信息是研发评审通过了，下周准备测试。"
    assert mood(msg, "自动") == "专注"
    result = ask(client, msg)
    assert result["answer"] == "研发评审通过了，下周准备测试。"
    assert not result["meta"]["checks"]
    assert grounding.audit(msg, "项目正式进入测试阶段，目前完成率为90%。")
    assert grounding.audit("帮我写工作报告", "昨天已交付 95%") and not grounding.audit(
        "帮我写工作报告，已交付 95%", "昨天已交付 95%"
    )
    assert grounding.unverified_claim("我已经为你设置了提醒。")


def test_user_can_drop_a_suggestion_permanently(client, llm):
    row = ask(client, "请记住，以后回答简短些")
    assert row["meta"]["candidates"]
    assert (
        client.post(
            "/api/turns/" + row["id"] + "/dismiss", json={"which": row["meta"]["candidates"][0]["content"]}
        ).status_code
        == 200
    )
    stored = client.get("/api/threads/" + row["thread"]).json()["turns"][0]
    assert not stored["meta"]["candidates"]


def test_no_invented_facts_in_short_report(client, llm):
    note = "帮我写一份周报。上周已确认交付范围，这周在准备样品。下周测试。"
    task = ask(client, note)
    assert "交付范围" in task["answer"] and "下周测试" in task["answer"]
    assert "[待补充]" in task["answer"] and "正式生产" not in task["answer"]
    assert not llm
    assert grounding.audit(note, "目前进度符合预期。")
    assert not grounding.structured_report("我需要润色下周的周报。当前已完成评估。")


def test_unspecified_report_dates_are_flagged():
    text = "帮我写周报。本周已完成样品核对，下周准备测试。"
    assert len(grounding.audit(text, "时间 2026-12-21 至 2026-12-27")) == 2
    assert grounding.audit(text, "12月28日完成样品核对。")
    assert not grounding.audit(text + "实际核对时间为2026-12-22。", "12月22日完成样品核对。")
    assert not grounding.audit(text, "样品编号 2.6 已核对。")
    assert not grounding.audit(text, "下周准备测试。")


def test_ab_prompt_does_not_supply_calendar_dates():
    from pilo.persona import prompt
    from pilo.store import Settings

    assert "本地日期" not in prompt(Settings(), "自动", "平静", [], evaluation=True)
