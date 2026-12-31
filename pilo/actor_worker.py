"""Offline MLX voice process. Launch only with Pilo's isolated interpreter and packaged voice.

The private pipe carries one JSON object per line in, length-prefixed 24 kHz signed 16-bit
mono frames out. Zero length marks completion. No file name or reference comes from a request.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import select
import struct
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "voices"
HZ = 24000
CAST = ("bubble", "mochi", "pip", "original")


def verify(path, expected):
    with path.open("rb") as source:
        if path.is_symlink() or hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError("Invalid voice model")


def parameters(text):
    # Preserve natural punctuation across the language switch, including the name in Mandarin.
    text = re.sub(r"(?<![a-zA-Z])pilo(?![a-zA-Z])", "Pylo", text, flags=re.I)
    han = len(re.findall("[一-鿿]", text))
    words = len(re.findall("[a-zA-Z]+(?:'[a-zA-Z]+)?", text))
    digits = len(re.findall(r"\d", text))
    limit = min(400, max(65, 32 + han * 6 + words * 11 + digits * 7))
    if han:
        text = re.sub(r"([一-鿿])[!,?]", lambda m: m[0].translate(str.maketrans(",!?", "，！？")), text)
    return text, "chinese" if han else "english", limit


def main():
    # Reserve a single fd for frames. Native libraries may write diagnostics to fd 1.
    sink = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    os.environ.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        HF_HUB_DISABLE_PROGRESS_BARS="1",
        TOKENIZERS_PARALLELISM="false",
    )
    model_dir = Path(sys.prefix) / "model"
    files = json.loads((ROOT / "model.json").read_text())["files"]
    for name, meta in files.items():
        verify(model_dir / name, meta["sha256"])
    import mlx.core as mx
    import numpy as np
    from mlx_audio.tts.utils import load_model

    model = load_model(str(model_dir))
    # Load once, from a closed set of bundled references. Requests can only select a key.
    cast = {}
    for voice in CAST:
        meta = json.loads((ROOT / f"{voice}.json").read_text())
        clip = ROOT / f"{voice}.wav"
        verify(clip, meta["sha256"])
        with wave.open(str(clip), "rb") as f:
            if (f.getframerate(), f.getsampwidth(), f.getnchannels()) != (HZ, 2, 1):
                raise ValueError("Invalid synthetic reference")
            data = np.frombuffer(f.readframes(f.getnframes()), dtype="<i2")
            cast[voice] = (mx.array(data.astype("f4") / 32768), meta["text"])

    def frame(pcm):
        sink.write(struct.pack(">I", len(pcm)))
        data = memoryview(pcm)
        while data:
            data = data[sink.write(data) :]

    # Exit on EOF or after five minutes of silence. Never keep the last response on disk.
    while select.select([sys.stdin], [], [], 300)[0]:
        line = sys.stdin.buffer.readline(8192)
        if not line:
            break
        data = json.loads(line)
        del line
        if data.get("warm"):
            frame(b"")
            continue
        # An open 2.1 window may send a final legacy request during an app upgrade.
        reference, transcript = cast[data.get("voice", "original")]
        prompt, lang, limit = parameters(data["text"])
        if not 0 < len(prompt) <= 500:
            raise ValueError("Invalid segment size")
        streaming = bool(data["stream"])
        mx.random.seed(75)
        n = 0
        for result in model.generate(
            text=prompt,
            lang_code=lang,
            temperature=0.72,
            top_p=0.9,
            max_tokens=limit,
            ref_audio=reference,
            ref_text=transcript,
            stream=streaming,
            streaming_interval=1.12,
        ):
            x = np.asarray(result.audio, dtype=np.float32).reshape(-1)
            if result.sample_rate != HZ or not np.isfinite(x).all():
                raise ValueError("Bad audio")
            if not x.size:
                continue
            n += x.size
            if n > HZ * 33:
                raise ValueError("Audio limit exceeded")
            # One gain throughout a stream prevents an audible jump at frame boundaries.
            gain = 1.12 if streaming else 0.84 / max(0.15, float(np.max(np.abs(x))))
            frame((np.clip(x * gain, -0.94, 0.94) * 32767).astype("<i2").tobytes())
        if n < 1200:
            raise ValueError("Empty performance")
        frame(b"")
        del prompt, data, result, x


if __name__ == "__main__":
    main()
