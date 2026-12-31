"""Optional PlanPilot acceptance cases. Copy into an isolated backend/tests directory."""
from datetime import timedelta
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select

from src.core.agent.nodes import chat
from src.core.agent.state import AgentState
from src.core.time import utc_now
from src.models import AgentFeedbackEvent, DecisionProposal, Goal, LearningEvent, User
from src.services.chat_memory import suggest
from src.services.feedback_learning_service import normalize_learning_events

PREFERENCE = "以后给领导看的汇报先说结论"


async def test_long_term_clause_survives_one_off_exception(db, goal_id):
    uid = (await db.get(Goal, goal_id)).user_id
    reply, candidate = await suggest(
        db, uid, f"请记住，{PREFERENCE}。这次不用列风险。", "personal", None
    )
    assert candidate is not None, reply
    assert candidate["content"] == PREFERENCE


async def test_report_preference_stays_out_of_casual_chat(client, auth, db, goal_id):
    uid = (await db.get(Goal, goal_id)).user_id
    result = await client.put(
        "/api/v1/coach/memories", headers=auth,
        json={"content": PREFERENCE, "confirmed": True, "days": 30},
    )
    assert result.status_code == 200
    graph = StateGraph(AgentState)
    graph.add_node("chat", chat.node)
    graph.add_edge(START, "chat")
    graph.add_edge("chat", END)
    runner = graph.compile()
    model = AsyncMock()
    model.ainvoke.return_value = AIMessage(content="好的。")
    with patch.object(chat, "create_interactive_llm", return_value=model):
        for message, expected in [("领导汇报开头怎么组织？", True), ("今天跑步很开心，想聊聊", False)]:
            model.reset_mock()
            async for _ in runner.astream_events(
                {"user_id": uid, "messages": [HumanMessage(content=message)]}, version="v2"
            ):
                pass
            assert model.ainvoke.called, message
            included = PREFERENCE in model.ainvoke.call_args.args[0][0].content
            assert included == expected, (message, included)


async def test_feedback_reaches_the_second_batch(db):
    user = User(email=f"{uuid4().hex}@example.com", username=uuid4().hex[:12], hashed_password="test")
    db.add(user)
    await db.flush()
    start = utc_now() - timedelta(hours=1)
    for n in range(501):
        pid = str(uuid4())
        db.add(DecisionProposal(id=pid, user_id=user.id, proposal_type="schedule", title="测试提议"))
    await db.flush()
    ids = list(await db.scalars(select(DecisionProposal.id).where(DecisionProposal.user_id == user.id)))
    for n, pid in enumerate(ids):
        time = start + timedelta(seconds=n)
        db.add(LearningEvent(user_id=user.id, aggregate_type="proposal", aggregate_id=pid,
                             event_type="ProposalRejected", occurred_at=time, created_at=time))
    await db.commit()
    batches = [await normalize_learning_events(db) for _ in range(3)]
    count = await db.scalar(select(func.count()).select_from(AgentFeedbackEvent).where(
        AgentFeedbackEvent.user_id == user.id
    ))
    assert count == 501, (batches, count)
    assert batches[-1] == 0
