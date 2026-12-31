"""Pilo's synthetic character voice. Fixed lines and live dialogue never share a writable cache."""

from __future__ import annotations

import atexit
import io
import json
import os
import re
import select
import struct
import subprocess
import sys
import threading
import time
import wave
from functools import lru_cache
from pathlib import Path

from .actor_worker import CAST

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "voices"
BUBBLE_BANKS = {"清亮": "bubble-light", "中性": "lines", "温润": "bubble-warm"}
CLIP_FOLDERS = (*BUBBLE_BANKS.values(), *(v for v in CAST if v != "bubble"))
HELPER = HERE / "actor_worker.py"
PACK = (
    Path(sys.executable).resolve().parent.parent / "Actor"
    if getattr(sys, "frozen", False)
    else HERE.parent / ".local/pilo-actor"
)
HZ = 24000
LOCK = threading.Lock()
_process: subprocess.Popen | None = None


def runtime_ready():
    if not (PACK / "installed.json").is_file() or not os.access(PACK / "bin/python3.12", os.X_OK):
        return False
    try:
        manifest = json.loads((ASSETS / "model.json").read_text())
        return (
            HELPER.is_file()
            and all((ASSETS / f"{name}.{ext}").is_file() for name in CAST for ext in ("wav", "json"))
            and all(
                (PACK / "model" / name).stat().st_size == meta["bytes"]
                for name, meta in manifest["files"].items()
            )
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False


def _normalized(text):
    return re.sub(r"\s+", "", text.translate(str.maketrans("，？！’", ",?!'")))


@lru_cache(maxsize=1)
def _repertoire():
    try:
        lines = json.loads((ASSETS / "lines.json").read_text())
        return {
            _normalized(text): f"{key}.wav" for key, text in lines.items() if re.fullmatch("[a-z0-9]+", key)
        }
    except (OSError, ValueError, TypeError):
        return {}


def prepared(text, voice="bubble", tone="中性"):
    """A clip belongs to exactly one actor. Never substitute another actor's take."""
    name = _repertoire().get(_normalized(text))
    if not name or voice not in CAST:
        return None
    folder = BUBBLE_BANKS.get(tone) if voice == "bubble" else voice
    if folder is None:
        return None
    path = ASSETS / folder / name
    return path if path.is_file() and not path.is_symlink() else None


def read_clip(path):
    with wave.open(str(path), "rb") as f:
        if (f.getnchannels(), f.getsampwidth(), f.getframerate()) != (
            1,
            2,
            HZ,
        ) or not 1200 < f.getnframes() <= HZ * 20:
            raise ValueError("Invalid bundled clip")
        return f.readframes(f.getnframes())


def close():
    global _process
    child, _process = _process, None
    if child is None:
        return
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=1)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()
    child.stdin.close()
    child.stdout.close()


atexit.register(close)


def _worker():
    global _process
    if _process is None or _process.poll() is not None:
        close()
        if not runtime_ready():
            raise OSError("Missing local voice")
        env = {
            key: os.environ[key]
            for key in ("HOME", "TMPDIR", "LANG", "LC_ALL", "USER")
            if key in os.environ
        }
        env["PATH"] = "/usr/bin:/bin"
        _process = subprocess.Popen(
            [str(PACK / "bin/python3.12"), "-IBu", str(HELPER)],
            cwd=PACK,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            bufsize=0,
            close_fds=True,
        )
    return _process


def _read(pipe, size, deadline):
    data = bytearray()
    while len(data) < size:
        available = select.select([pipe], [], [], max(0, deadline - time.monotonic()))[0]
        if not available:
            raise TimeoutError("Local voice timeout")
        block = os.read(pipe.fileno(), size - len(data))
        if not block:
            raise OSError("Voice worker stopped")
        data.extend(block)
    return bytes(data)


def perform(text, *, stream=False, voice="bubble", tone="中性"):
    """Short messages are synthesized in one take. Interrupted streams retire the worker."""
    if voice not in CAST or tone not in BUBBLE_BANKS:
        raise ValueError("Unsupported voice")
    effect = None
    if text and voice != "original":
        import numpy as np

        from .character import Character, finish

        effect = Character(voice, tone)
    with LOCK:
        complete = False
        try:
            child = _worker()
            request = {"text": text, "stream": stream, "voice": voice} if text else {"warm": True}
            child.stdin.write(json.dumps(request, ensure_ascii=False).encode() + b"\n")
            deadline = time.monotonic() + 55
            total = 0
            while True:
                size = struct.unpack(">I", _read(child.stdout, 4, deadline))[0]
                if not size:
                    if text and not total:
                        raise OSError("Empty audio")
                    complete = True
                    if effect is not None:
                        end = effect.push([], final=True)
                        if end.size:
                            yield finish(end)
                    break
                total += size
                if size % 2 or total > HZ * 2 * 33:
                    raise ValueError("Invalid PCM frame")
                block = _read(child.stdout, size, deadline)
                if effect is None:
                    yield block
                    continue
                samples = effect.push(np.frombuffer(block, dtype="<i2").astype("f4") / 32768)
                if samples.size:
                    yield finish(samples)
        finally:
            if not complete:
                close()


def warm():
    if not runtime_ready():
        return False
    if LOCK.locked():
        return True
    try:
        list(perform(""))
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def tempo(pcm, rate):
    """Time-stretch speech by matching overlapping waves. Preserve the actor's vocal pitch."""
    if abs(rate - 1) < 0.001:
        return pcm
    import numpy as np

    x = np.frombuffer(pcm, dtype="<i2").astype("f4")
    # 40 ms windows with a 20 ms crossfade, and up to 10 ms alignment correction.
    hop = 480
    radius = 240
    if len(x) < hop * 2:
        return pcm
    length = round(len(x) / rate)
    pad = np.pad(x, (0, hop * 4))
    out = np.zeros(length + 2 * hop, dtype="f4")
    window = np.sin(np.linspace(0, np.pi / 2, hop, dtype="f4")) ** 2
    out[: hop * 2] = pad[: hop * 2]
    for i in range(hop, length, hop):
        start = max(0, round(i * rate) - radius)
        search = pad[start : start + hop + radius * 2]
        previous = out[i : i + hop]
        dot = np.correlate(search, previous, mode="valid")
        sums = np.cumsum(np.r_[0.0, search**2])
        similarity = dot / np.sqrt(np.maximum(1.0, sums[hop:] - sums[:-hop]))
        offset = start + int(similarity.argmax())
        out[i : i + hop] = previous * (1 - window) + pad[offset : offset + hop] * window
        out[i + hop : i + hop * 2] = pad[offset + hop : offset + hop * 2]
    out[length - 100 : length] *= np.linspace(1, 0, 100)
    return out[:length].astype("<i2").tobytes()


def wav(pcm, rate):
    b = io.BytesIO()
    with wave.open(b, "wb") as f:
        f.setparams((1, 2, HZ, 0, "NONE", ""))
        f.writeframes(tempo(pcm, rate))
    return b.getvalue()
