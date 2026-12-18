#!/usr/bin/env python3
"""The example sounds of the soundboard (deckforge/data/sounds), synthesised here – no samples from anywhere."""
import math
import random
import struct
import wave
from pathlib import Path

RATE = 22050
OUT = Path(__file__).resolve().parent.parent / "deckforge/data/sounds"
rnd = random.Random(7)


def write(name, samples):
    peak = max(1e-9, max(abs(s) for s in samples))
    with wave.open(str(OUT / name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(b"".join(struct.pack("<h", int(s / peak * 0.85 * 32767)) for s in samples))


def tone(freq, dur, decay=4.0, harmonics=((1, 1.0),), start=0.0, buf=None):
    n = int(dur * RATE)
    buf = buf if buf is not None else [0.0] * int((start + dur) * RATE + 1)
    s0 = int(start * RATE)
    for i in range(n):
        t = i / RATE
        env = math.exp(-decay * t) * min(1.0, t * 400)
        buf[s0 + i] += env * sum(a * math.sin(2 * math.pi * freq * h * t) for h, a in harmonics)
    return buf


def noise(dur, decay, start, buf, lowpass=0.0, amp=1.0):
    last = 0.0
    for i in range(int(dur * RATE)):
        t = i / RATE
        x = rnd.uniform(-1, 1)
        last = lowpass * last + (1 - lowpass) * x
        buf[int(start * RATE) + i] += amp * last * math.exp(-decay * t) * min(1.0, t * 800)


def ding():
    b = tone(1318.5, 1.6, 3.0, ((1, 1), (2.76, 0.35), (5.4, 0.12)))
    return tone(1760, 1.2, 3.5, ((1, 0.6), (2.76, 0.2)), start=0.12, buf=b + [0.0] * RATE)


def tada():
    b = [0.0] * int(1.6 * RATE)
    brass = ((1, 1), (2, 0.5), (3, 0.35), (4, 0.2), (5, 0.1))
    for k, (f, st) in enumerate(((523.25, 0.0), (659.25, 0.09), (783.99, 0.18))):
        tone(f, 0.3, 6, brass, st, b)
    for f in (523.25, 659.25, 783.99, 1046.5):
        tone(f, 1.2, 2.2, brass, 0.3, b)
    return b


def buzzer():
    n = int(0.9 * RATE)
    out = []
    for i in range(n):
        t = i / RATE
        sq = sum((1 if math.sin(2 * math.pi * f * t) > 0 else -1) for f in (98, 104))
        out.append(sq * min(1.0, t * 200) * min(1.0, (0.9 - t) * 30))
    return out


def badumtss():
    b = [0.0] * int(1.6 * RATE)
    tone(180, 0.25, 14, ((1, 1), (1.5, 0.3)), 0.0, b)
    noise(0.12, 30, 0.0, b, 0.6, 0.4)
    tone(120, 0.3, 12, ((1, 1), (1.5, 0.3)), 0.22, b)
    noise(0.12, 30, 0.22, b, 0.6, 0.4)
    noise(1.1, 3.2, 0.5, b, 0.0, 0.9)
    return b


OUT.mkdir(parents=True, exist_ok=True)
for name, fn in (("Ding.wav", ding), ("Tada.wav", tada), ("Buzzer.wav", buzzer), ("Ba-dum-tss.wav", badumtss)):
    write(name, fn())
print(sorted(p.name for p in OUT.iterdir()))
