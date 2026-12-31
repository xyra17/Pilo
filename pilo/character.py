"""Small character resonances for Pilo, shared by live speech and fixed performances.

The actors supply their own phrasing and Mandarin tones. Bubble also uses a
time-preserving pitch shift, so the same line keeps its rhythm in all three registers.
Rolling overlap avoids seams at arbitrary transport boundaries.
"""

from __future__ import annotations

import math

import numpy as np

RATE = 24000
FRAME = 768
HOP = FRAME // 4
PROFILES = {"mochi": 1.085, "pip": 1.20}
# Pitch ratio, resonance compensation, low-mid gain and upper-mid gain (dB).
BUBBLE = {
    "清亮": (0.865, 1.17, 0.55, -1.5),
    "中性": (0.8125, 1.21, 0.80, -2.0),
    "温润": (0.748, 1.26, 1.0, -2.1),
}
WINDOW = np.hanning(FRAME + 1)[:-1].astype("f4")
FREQ = np.fft.rfftfreq(FRAME, 1 / RATE).astype("f4")
# Smooth the log spectrum on a scale wider than the harmonic spacing of these voices.
QUEF = np.minimum(np.arange(FRAME), FRAME - np.arange(FRAME))
LIFTER = np.exp(-((QUEF / 21.0) ** 4)).astype("f4")


class _RoundPitch:
    """Lower the register without dragging out words. Align adjacent grains before fading."""

    def __init__(self, ratio: float):
        self.hop = h = 288
        self.search = s = 105
        # Cubic interpolation weights are identical at every grain; the anchor advances
        # exactly one hop in the input, so pitch changes never accumulate a timing error.
        positions = (np.arange(2 * h + 2 * s) - s - h) * ratio + h
        pos = np.floor(positions).astype(int)
        t = (positions - pos).astype("f4")
        self.weights = (
            -0.5 * t * (1 - t) ** 2,
            1 - 2.5 * t * t + 1.5 * t**3,
            0.5 * t + 2 * t * t - 1.5 * t**3,
            -0.5 * t * t * (1 - t),
        )
        self.margin = margin = max(1 - int(pos[0]), 0)
        self.extent = margin + int(pos[-1]) + 3
        self.read = pos + margin
        self.buf = np.zeros(h + margin, dtype="f4")
        self.tail = None
        self.fade = np.sin(np.arange(h) * np.pi / (2 * h)).astype("f4") ** 2
        self.penalty = (0.052 * ((np.arange(2 * s + 1) - s) / s) ** 2).astype("f4")
        self.remaining = 0

    def push(self, x, *, final=False):
        self.remaining += len(x)
        self.buf = np.concatenate((self.buf, np.asarray(x, dtype="f4")))
        if final:
            self.buf = np.pad(self.buf, (0, self.extent))
        out = []
        h = self.hop
        start = 0
        while start + self.extent <= len(self.buf):
            source = self.buf[start:]
            pos = self.read
            w = self.weights
            y = (
                source[pos - 1] * w[0]
                + source[pos] * w[1]
                + source[pos + 1] * w[2]
                + source[pos + 2] * w[3]
            )
            prev = self.tail
            index = self.search
            if prev is not None:
                energy = float(prev @ prev)
                if energy > 1e-6:
                    window = y[:-h]
                    xy = np.correlate(window, prev, "valid")
                    ss = np.empty(len(window) + 1, dtype="f8")
                    ss[0] = 0
                    np.cumsum(window**2, out=ss[1:], dtype="f8")
                    # Symmetric normalization also penalizes sudden gain changes.
                    quality = 2 * xy / (ss[h:] - ss[:-h] + energy)
                    index = int(np.argmax(quality - self.penalty))
                out.append(prev + (y[index : index + h] - prev) * self.fade)
            self.tail = y[index + h : index + 2 * h].copy()
            start += h
        self.buf = self.buf[start:].copy()
        if not out:
            return np.empty(0, dtype="f4")
        result = np.concatenate(out)[: self.remaining]
        self.remaining -= len(result)
        return result


class Character:
    def __init__(self, name: str, tone: str = "中性"):
        self.pitch = None
        if name == "bubble":
            shift, ratio, body, top = BUBBLE[tone]
            self.pitch = _RoundPitch(shift)
        else:
            ratio = PROFILES[name]
        self.name = name
        self.offset = 0
        self.received = 0
        self.skip = FRAME - HOP
        self.buffer = np.zeros(self.skip, dtype="f4")
        self.tail = np.zeros(FRAME - HOP, dtype="f4")
        self.delay = np.zeros(101, dtype="f4")
        bins = np.arange(len(FREQ)) / ratio
        self.low = bins.astype(int)
        self.frac = (bins - self.low).astype("f4")
        self.weight = np.clip((FREQ - 260) / 500, 0, 1) * np.clip((7400 - FREQ) / 2800, 0, 1)
        if name == "bubble":
            bass = np.exp(-(((FREQ - 690) / 500) ** 2))
            edge = np.exp(-(((FREQ - 3550) / 1780) ** 2))
            soften = np.clip((FREQ - 5700) / 3900, 0, 1)
            self.colour = 10 ** ((body * bass + top * edge - 2.3 * soften) / 20)
            return
        hz, warmth, presence = {
            "mochi": (950, 1.6, -0.8),
            "pip": (1700, -1.9, 1.5),
        }[name]
        bass = np.exp(-(((FREQ - 540) / 390) ** 2))
        vowels = np.exp(-(((FREQ - hz) / 700) ** 2))
        soften = np.clip((FREQ - 5700) / 4200, 0, 1)
        self.colour = 10 ** ((warmth * bass + presence * vowels - 2.1 * soften) / 20)

    def _shape(self, blocks):
        spectrum = np.fft.rfft(blocks * WINDOW)
        amplitude = np.abs(spectrum)
        logmag = np.log(np.maximum(amplitude, amplitude.max(axis=1, keepdims=True) * 0.001 + 1e-7))
        envelope = np.fft.rfft(np.fft.irfft(logmag) * LIFTER).real
        shifted = envelope[:, self.low] * (1 - self.frac) + envelope[:, self.low + 1] * self.frac
        change = np.clip(shifted - envelope, -0.76, 0.76) * self.weight
        # Hann, 75% overlap. The squared windows sum to exactly 1.5.
        return np.fft.irfft(spectrum * (self.colour * np.exp(change))) * (WINDOW / 1.5)

    def push(self, x, *, final=False):
        self.received += len(x)
        self.buffer = np.concatenate((self.buffer, np.asarray(x, dtype="f4")))
        if final:
            self.buffer = np.pad(self.buffer, (0, FRAME))
        if self.buffer.size < FRAME:
            return np.empty(0, dtype="f4")
        blocks = np.lib.stride_tricks.sliding_window_view(self.buffer, FRAME)[::HOP]
        n = len(blocks) * HOP
        out = np.zeros(n + FRAME - HOP, dtype="f4")
        out[: FRAME - HOP] = self.tail
        for start in range(0, len(blocks), 128):
            shaped = self._shape(blocks[start : start + 128])
            for i, w in enumerate(shaped):
                j = (i + start) * HOP
                out[j : j + FRAME] += w
        self.tail = out[n:].copy()
        self.buffer = self.buffer[n:].copy()
        y = out[self.skip : n]
        self.skip = max(0, self.skip - n)
        y = y[: self.received - self.offset]
        if self.name == "pip" and len(y):
            # One quiet modulated double gives the wind-up toy a distinct texture.
            # Its phase and delay survive chunk boundaries. Silence always stays silent.
            t = (self.offset + np.arange(len(y))) * (2 * math.pi / RATE)
            history = np.concatenate((self.delay, y))
            at = np.arange(len(y)) + 29.0 + 8.7 * np.sin(9.35 * t) + 2.1 * np.sin(23.2 * t)
            idx = at.astype(int)
            other = history[idx] + (at - idx) * (history[idx + 1] - history[idx])
            self.delay = history[-101:].copy()
            y = y * (0.88 + 0.09 * np.sin(47 * t)) + 0.23 * other
        self.offset += len(y)
        samples = np.asarray(y, dtype="f4")
        return self.pitch.push(samples, final=final) if self.pitch is not None else samples


def finish(x):
    """Keep small consonants intact while leaving headroom for the loudest peaks."""
    return (0.93 * np.tanh(x / 0.93) * 32767).astype("<i2").tobytes()
