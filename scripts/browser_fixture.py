"""Run the real Mac API with a local deterministic model and a throw-away database."""

import asyncio
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import uvicorn

from pilo import devices, models
from pilo.app import create_app


async def completion(dialog, model, cfg, stats):
    stats.input = 420
    stats.output = 68
    message = dialog[-1]["content"]
    if "情景对练" in dialog[0]["content"]:
        yield "That sounds good. What time works for you?"
        return
    if "故意中断" in message:
        yield "还没说完"
        await asyncio.sleep(10)
        return
    if "私密" in message:
        yield "我会在这个窗口里听你说。"
        return
    if "附件" in message:
        yield "本轮提供了测试材料。" if "小岛读书会" in dialog[0]["content"] else "这一轮没有资料。"
        return
    if "用时" in message:
        yield "这是新的回复。"
        return
    for token in ["我在听。", "\n\n", "今天我们只聊一件事，", "慢慢来。"]:
        await asyncio.sleep(0.055)
        yield token


async def status(cfg):
    return {
        "ready": True,
        "model": cfg.model or "qwen3:14b",
        "models": ["qwen3:14b", "mistral:7b"],
        "cloud_available": False,
        "cloud_host": "",
        "default": "qwen3:14b",
    }


if __name__ == "__main__":
    models.completion = completion
    models.catalog = status
    devices.lan_address = lambda: "127.0.0.1"
    with tempfile.TemporaryDirectory(prefix="pilo-e2e-") as origin:
        app = create_app(Path(origin) / "test.db")
        store = app.state.store
        store.configure(store.settings().model_copy(update={"semantic": False}))
        archive = "--archive" in sys.argv
        if archive:
            from archive_smoke import populate

            from pilo.growth import maintain_reviews

            year = date.today().year
            populate(store, date(year - 3, 1, 1), date(year, 1, 1))
            maintain_reviews(store)
        port = 0 if archive or "--isolated" in sys.argv else 8779
        uvicorn.run(app, host="127.0.0.1", port=port, access_log=False)
