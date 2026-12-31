"""Local Mandarin/English synthesis. Never retain conversations, waveforms or utterances."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import re
import subprocess
import sys
import tempfile
import threading
import unicodedata
import wave
from functools import lru_cache
from pathlib import Path

from fastapi import HTTPException
from pydantic import Field

from . import actor
from .store import BubbleTone, Strict, VoicePreset, check

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / ("pilo-voice" if getattr(sys, "frozen", False) else ".local/pilo-voice")
REQUIRED = (
    "model.onnx",
    "voices.bin",
    "lexicon-us-en.txt",
    "lexicon-zh.txt",
    "tokens.txt",
    "phone-zh.fst",
    "date-zh.fst",
    "number-zh.fst",
)
STYLES = {"star": (0, 1.02), "cloud": (1, 0.99), "pine": (2, 0.96)}
PACE = {"倾听": 0.91, "雀跃": 1.05, "好奇": 1.02, "谨慎": 0.94, "满足": 0.96}
LOCK = threading.Lock()
HZ = 24000


class Speak(Strict):
    text: str = Field(min_length=1, max_length=6000)
    voice: VoicePreset = "bubble"
    tone: BubbleTone = "中性"
    stream: bool = False
    rate: float = Field(1, ge=0.5, le=2)
    mood: str = Field("平静", max_length=24)


@lru_cache(maxsize=1)
def verified(root: Path) -> bool:
    """A malformed weight table can terminate the native runtime. Check it before loading."""
    try:
        meta = json.loads((root / "pilo.json").read_text())
        if (
            list(meta["styles"]) != list(STYLES)
            or (root / "voices.bin").stat().st_size != 103 * 510 * 256 * 4
        ):
            return False
        for name in REQUIRED:
            with (root / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != meta["sha256"][name]:
                    return False
        return True
    except (OSError, ValueError, TypeError, KeyError):
        return False


def available():
    return (
        (PACK / "pilo.json").exists()
        and importlib.util.find_spec("sherpa_onnx") is not None
        and importlib.util.find_spec("numpy") is not None
        and verified(PACK)
    )


def system_available():
    return sys.platform == "darwin" and Path("/usr/bin/say").is_file()


@lru_cache(maxsize=1)
def engine():
    import sherpa_onnx as sherpa

    model = sherpa.OfflineTtsKokoroModelConfig(
        model=str(PACK / "model.onnx"),
        voices=str(PACK / "voices.bin"),
        tokens=str(PACK / "tokens.txt"),
        lexicon=",".join(str(PACK / n) for n in ("lexicon-us-en.txt", "lexicon-zh.txt")),
    )
    config = sherpa.OfflineTtsConfig(
        model=sherpa.OfflineTtsModelConfig(kokoro=model, num_threads=3),
        rule_fsts=",".join(str(PACK / f"{name}-zh.fst") for name in ("phone", "date", "number")),
        silence_scale=0.35,
    )
    check(config.validate(), "本机语音包需要重新准备", 503)
    return sherpa.OfflineTts(config)


def clean(text):
    text = unicodedata.normalize("NFKC", text).replace("’", "'").replace("‘", "'")
    text = re.sub(r"(?<![A-Za-z])pilo(?![A-Za-z])", " Pilo ", text, flags=re.I)
    text = re.sub(r"https?://\S+", " ", text, flags=re.I)
    text = re.sub(r"[^a-zA-Z0-9一-鿿。!?、.,:;%+（）()' \n\-]", " ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r" +([。!?.,:;])", r"\1", text).strip()


def sentences(text):
    """Bound acoustic context and prefer a sentence/word break to cutting a word."""
    for part in re.split(r"(?<=[。!?])|(?<=\.)(?=\s|[一-鿿])|\n+", text):
        part = part.strip()
        while part:
            limit = 62 if re.search("[一-鿿]", part[:100]) else 180
            pos = len(part)
            if pos > limit:
                pos = max((part.rfind(c, 0, limit) + 1 for c in ",;、 "), default=0)
                if pos < limit // 3:
                    pos = limit
            piece, part = part[:pos].strip(), part[pos:].strip()
            if re.search("[一-鿿a-zA-Z0-9]", piece):
                yield piece


def speed(body, text, scale):
    english = not re.search("[一-鿿]", text) and re.search("[a-zA-Z]", text)
    return min(2, max(0.5, body.rate * PACE.get(body.mood, 1) * scale * (0.92 if english else 1)))


def neural(body, parts):
    import numpy as np

    sid, scale = STYLES[body.voice]
    tts = engine()
    blocks = []
    for part in parts:
        audio = tts.generate(text=part, sid=sid, speed=speed(body, part, scale))
        x = np.asarray(audio.samples, dtype=np.float32)
        if x.size < 240 or not np.all(np.isfinite(x)):
            raise ValueError("Empty or invalid audio")
        # Keep soft consonants and ends of questions. Set comparable levels across all three styles.
        active = np.flatnonzero(np.abs(x) > 0.003)
        if not len(active):
            raise ValueError("Silent audio")
        x = x[max(0, active[0] - 1200) : active[-1] + 2400].copy()
        x *= min(1.8, 0.091 / max(0.002, float(np.sqrt(np.mean(x**2)))), 0.92 / np.max(np.abs(x)))
        ramp = np.linspace(0, 1, min(100, len(x) // 2))
        x[: len(ramp)] *= ramp
        x[-len(ramp) :] *= ramp[::-1]
        blocks.append((x * 32767).astype("<i2").tobytes())
    return blocks


def system_runs(text):
    """Keep Pilo and English phrases on the local English voice, even within Mandarin."""
    for m in re.finditer(r"[A-Za-z][A-Za-z'\-]*(?:[ ,]+[A-Za-z][A-Za-z'\-]*)*[.?!,]?|[^A-Za-z]+", text):
        run = m.group().strip()
        if re.search("[A-Za-z]", run):
            yield "Samantha", run
        elif re.search("[一-鿿0-9]", run):
            yield "Tingting", run


def mac(body, parts):
    check(system_available(), "请在 Mac 上准备本机语音包", 503)
    blocks = []
    with tempfile.TemporaryDirectory(prefix="pilo-tts-") as tmp:
        path = Path(tmp) / "speech.wav"
        for part in parts:
            block = bytearray()
            for voice, words in system_runs(part):
                rate = speed(body, words, 1)
                # Plain stdin only. Never treat a reply as say flags, paths or embedded commands.
                words = re.sub(r"\bPilo\b", "Pie-low", words)
                p = subprocess.run(
                    [
                        "/usr/bin/say",
                        "-v",
                        voice,
                        "-r",
                        str(round(185 * rate)),
                        "-o",
                        str(path),
                        "--file-format=WAVE",
                        "--data-format=LEI16@24000",
                    ],
                    input=words.encode(),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                    timeout=20,
                )
                check(p.returncode == 0 and path.exists(), "本机声音不可用", 503)
                with wave.open(str(path), "rb") as f:
                    check(
                        (f.getnchannels(), f.getsampwidth(), f.getframerate()) == (1, 2, HZ),
                        "语音格式不可用",
                        503,
                    )
                    block.extend(f.readframes(f.getnframes()))
                path.unlink()
            if block:
                blocks.append(bytes(block))
    return blocks


def validated(body: Speak):
    text = clean(body.text)
    parts = list(sentences(text))
    check(parts, "这段内容没有可朗读的文字", 422)
    # The UI sends a short first sentence, then prefetches just one segment during playback.
    # Bound each independent job even when a client disconnects during native inference.
    check(len(text) <= 500 and len(parts) <= 24, "请分段朗读这段文字", 413)
    return " ".join(text.splitlines()), parts


def cartoon_rate(body):
    # Small changes keep a familiar timbre, even when the words switch language.
    return min(
        2, max(0.5, body.rate * {"倾听": 0.94, "谨慎": 0.96, "雀跃": 1.035, "满足": 0.98}.get(body.mood, 1))
    )


def streaming(body):
    if not body.stream or body.voice not in actor.CAST or body.rate != 1:
        return None
    text, _ = validated(body)
    if actor.prepared(text, body.voice, body.tone) or not actor.runtime_ready() or len(text) > 200:
        return None
    return actor.perform(text, voice=body.voice, tone=body.tone, stream=True)


def render(body: Speak):
    text, parts = validated(body)
    if body.voice in actor.CAST:
        try:
            path = actor.prepared(text, body.voice, body.tone)
            if path:
                return actor.wav(actor.read_clip(path), cartoon_rate(body)), body.voice
            if actor.runtime_ready():
                segments = [text] if len(text) <= 200 else parts
                pcm = bytes(2 * round(HZ * 0.13)).join(
                    b"".join(actor.perform(s, voice=body.voice, tone=body.tone)) for s in segments
                )
                return actor.wav(pcm, cartoon_rate(body)), body.voice
        except (
            ImportError,
            OSError,
            RuntimeError,
            ValueError,
            subprocess.SubprocessError,
            wave.Error,
            EOFError,
        ):
            pass
        # A missing optional runtime must not strand the user with a silent assistant.
        body = body.model_copy(update={"voice": "star"})
    with LOCK:
        local = body.voice != "system" and available()
        try:
            blocks = neural(body, parts) if local else mac(body, parts)
        except (ImportError, OSError, RuntimeError, ValueError, subprocess.SubprocessError, wave.Error):
            raise HTTPException(503, "这次合成没有完成，可以切换到系统声音重试") from None
    check(blocks, "没有生成可以播放的声音", 422)
    pause = 0.22 if body.mood == "倾听" else 0.12
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as result:
        result.setparams((1, 2, HZ, 0, "NONE", ""))
        result.writeframes(bytes(round(HZ * pause) * 2).join(blocks))
    return buffer.getvalue(), "pilo" if local else "system"
