"""Make a small, reproducible audition kit without reading the user's settings or history."""

from __future__ import annotations

import argparse
import io
import json
import sys
import wave
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pilo import actor
from pilo.actor import CAST
from pilo.speech import HZ, STYLES, Speak, render

ROOT = Path(__file__).resolve().parents[1]
LINES = {
    "zh": "我是 Pilo。今天过得怎么样？",
    "en": "Hi, I'm Pilo. How was your day?",
    "mixed": "嗨，我是 Pilo。How was your day?",
    "coffee": "What would you like to drink? 你想喝点什么？ A small latte, please.",
}
LIVE = {
    "library": "小声一点，图书馆里的小猫睡着了。",
    "ready": "准备好了吗？一起出发吧！Ready? Let's go!",
    "tea": "Can I have a cup of tea, please?",
}


def dialogue(out):
    if not actor.runtime_ready():
        raise SystemExit("先用 scripts/prepare_actor.py 准备本机角色声音。")
    for key, text in LIVE.items():
        for voice in CAST:
            assert actor.prepared(text, voice) is None, "请选一条未预录的台词"
            data = b"".join(actor.perform(text, stream=True, voice=voice))
            with wave.open(str(out / f"Pilo-{voice}-{key}.wav"), "wb") as clip:
                clip.setparams((1, 2, HZ, 0, "NONE", ""))
                clip.writeframes(data)
            print(f"PASS  {voice} · {key}  {len(data) / (2 * HZ):.2f}s", flush=True)
    (out / "dialogue.json").write_text(json.dumps(LIVE, ensure_ascii=False, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="同时合成三句全新对白，供离线试听页对比")
    args = parser.parse_args()
    out = ROOT / "artifacts/voice"
    out.mkdir(parents=True, exist_ok=True)
    fixed = json.loads((ROOT / "pilo/voices/lines.json").read_text())
    for name in CAST:
        for key in ("hello", "chinese", "english", "tap", "rest", "slow", "coffee", "photo", "fox"):
            data, backend = render(Speak(text=fixed[key], voice=name))
            if backend != name:
                raise SystemExit("缺少动画配音样本。")
            path = out / f"Pilo-{name}-{key}.wav"
            path.write_bytes(data)
            print(f"PASS  {path.name}  {(len(data) - 44) / (2 * HZ):.2f}s", flush=True)
    for voice in STYLES:
        for name, text in LINES.items():
            if voice != "star" and name != "mixed":
                continue
            data, backend = render(
                Speak(
                    text=text,
                    voice=voice,
                    mood="好奇" if name != "coffee" else "平静",
                    rate=0.86 if name == "coffee" else 1,
                )
            )
            if backend != "pilo":
                raise SystemExit("请先运行 scripts/prepare_voice.py。")
            with wave.open(io.BytesIO(data), "rb") as clip:
                assert (clip.getnchannels(), clip.getsampwidth(), clip.getframerate()) == (1, 2, HZ)
                samples = array("h", clip.readframes(clip.getnframes()))
                duration = len(samples) / HZ
                peak = max(map(abs, samples)) / 32768
                assert 1 < duration < 18 and 0.08 < peak < 0.95
            path = out / f"Pilo-{voice}-{name}.wav"
            path.write_bytes(data)
            print(f"PASS  {path.name}  {duration:.2f}s  peak {peak:.3f}", flush=True)
    if args.live:
        dialogue(out)


if __name__ == "__main__":
    main()
