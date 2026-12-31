"""Exercise the installed local models against an isolated Pilo database, without cloud APIs."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pilo.app import create_app
from pilo.growth import TEMPLATES
from pilo.store import Settings


async def run():
    async with httpx.AsyncClient(base_url="http://127.0.0.1:11434", timeout=4, trust_env=False) as host:
        names = [m["name"] for m in (await host.get("/api/tags")).json()["models"]]
        print("Models present:", ", ".join(names), flush=True)
    with TemporaryDirectory(prefix="pilo-acceptance-") as directory:
        app = create_app(Path(directory) / "accept.db")
        db = app.state.store
        db.configure(Settings(max_tokens=420, temperature=0.1))
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://127.0.0.1:8765",
            headers={"X-Pilo": "1"},
            timeout=210,
        ) as c:

            async def chat(message, **kw):
                start = monotonic()
                r = await c.post("/api/stream", json={"message": message, **kw})
                r.raise_for_status()
                chunks = [json.loads(line) for line in r.text.splitlines()]
                assert chunks[-1]["event"] == "done", chunks[-1]
                t = chunks[-1]["turn"]
                print(
                    json.dumps(
                        {
                            "seconds": round(monotonic() - start, 2),
                            "chunks": len(chunks),
                            "message": message,
                            "answer": t["answer"],
                            "used": t["meta"]["used"],
                            "mode": t["meta"]["mood"],
                            "skill": t["meta"]["skill"],
                            "tokens": t["meta"]["usage"]["output"],
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                return t

            a = await chat("今天有点累。你先陪我坐一会儿，不用分析，也别给建议。")
            assert not a["meta"]["used"] and a["meta"]["mood"] == "倾听"
            b = await chat("明天上午九点提醒我核对汇报，之后别主动追问。", thread=a["thread"])
            assert b["meta"]["reminder"] and not db.rows("SELECT * FROM reminders")
            preference = await chat("请记住，以后给领导看的汇报先说结论。这次不用列风险。")
            item = preference["meta"]["candidates"][0]
            memo = (await c.post("/api/memories", json={**item, "origin": preference["id"]})).json()[0]
            applied = await chat("请给领导写一份周报开头。唯一已知信息是研发评审通过了，下周准备测试。")
            assert applied["answer"] == "研发评审通过了，下周准备测试。" and not applied["meta"]["checks"]
            applied = await chat(
                "请给领导写一份简短的研发周报。本周研发评审通过了，下周准备测试。保留时间顺序。"
            )
            assert memo["id"] in applied["meta"]["used"]
            assert not (await chat("我刚刚完成今天的跑步，想和你分享这件小事。"))["meta"]["used"]
            sample = await chat("帮我拟一份给客户的项目进度汇报，没有提供数据的部分请留空。")
            assert not sample["meta"]["used"] and "[已完成事项" in sample["answer"]
            cat = await chat("请记住，我的猫叫蓝莓。")
            saved = (
                await c.post("/api/memories", json={**cat["meta"]["candidates"][0], "origin": cat["id"]})
            ).json()[0]
            pet = await chat("我养的宠物叫什么？")
            assert saved["id"] in pet["meta"]["used"] and "蓝莓" in pet["answer"]
            before = db.threads()
            private = await chat("请用一句话告诉我这是什么对话。", temporary=True)
            assert not private["thread"] and db.threads() == before
            name, word, steps, pos, neg = TEMPLATES["工作汇报"]
            case = {
                "name": name,
                "trigger": word,
                "steps": steps,
                "positive": pos + "。本周已完成样品核对，下周准备测试。",
                "negative": neg,
                "scope": "工作汇报",
            }
            skill = (await c.post("/api/skills", json=case)).json()
            test = await c.post(f"/api/skills/{skill['id']}/1/test?generate=true")
            assert test.status_code == 200, test.text[:250]
            result = test.json()
            print("A/B:", json.dumps(result, ensure_ascii=False), flush=True)
            assert result["passed"]
            assert (
                await c.post(f"/api/skills/{skill['id']}/switch", json={"version": 1})
            ).status_code == 200
            exact = await chat("帮我写一份周报。上周已确认交付范围，这周在准备样品。")
            assert (
                exact["meta"]["skill"]
                and "这周在准备样品" in exact["answer"]
                and "正式生产" not in exact["answer"]
            )
            base = f"/api/skills/{skill['id']}"
            compact = {
                **case,
                "steps": "只写一句，以「本周摘要」四个字开头。把进展和下一步连起来。未提供风险时省略风险，不要加入日期或标题。",
            }
            version = (await c.post(base + "/versions", json=compact)).raise_for_status().json()
            assert version["version"] == 2
            revised = (await c.post(base + "/2/test?generate=true")).raise_for_status().json()
            sample = revised["cases"][0]
            print("Revised sample:", sample["old"], "→", sample["new"], flush=True)
            assert revised["passed"] and revised["before"] == 1 and revised["changed"] == 1, revised
            assert sample["old_source"] == "template" and sample["new_source"] == "model"
            assert "本周摘要" in sample["new"] and "下周" in sample["new"]
            before_change = await chat(case["positive"])
            assert before_change["answer"] == sample["old"]
            (await c.post(base + "/switch", json={"version": 2})).raise_for_status()
            changed = await chat(case["positive"])
            assert changed["meta"]["skill"]["version"] == 2
            assert (
                "本周摘要" in changed["answer"]
                and "核对" in changed["answer"]
                and "下周" in changed["answer"]
            )
            assert not changed["meta"]["checks"]
            (await c.post(base + "/switch", json={"version": 1})).raise_for_status()
            rolled_back = await chat(case["positive"])
            assert rolled_back["answer"] == before_change["answer"]
            assert rolled_back["meta"]["skill"]["version"] == 1
            print("PASS  live local editing, comparison, explicit enable and rollback", flush=True)
            print(
                "Local acceptance complete. Indexed memories:",
                len(db.rows("SELECT model FROM vectors")),
                flush=True,
            )


if __name__ == "__main__":
    asyncio.run(run())
