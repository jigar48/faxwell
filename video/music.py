"""Composes assets/music.m4a from scratch, so there is nothing to license. Needs numpy and ffmpeg."""
import subprocess
import wave
from pathlib import Path

import numpy as np

SR, BPM, BARS = 44100, 104, 56
BEAT = 60 / BPM
N = int(SR * BEAT * 4 * BARS)
rng = np.random.default_rng(3)
dry, wet, duck = np.zeros((N, 2)), np.zeros((N, 2)), np.ones(N)
hz = lambda m: 440 * 2 ** ((m - 69) / 12)  # noqa: E731


def put(bus, start, sound, pan=0.0, gain=1.0):
    i = int(start * SR)
    if i < N:
        s = sound[:N - i] * gain
        bus[i:i + len(s), 0] += s * np.cos((pan + 1) * np.pi / 4)
        bus[i:i + len(s), 1] += s * np.sin((pan + 1) * np.pi / 4)


def pad(note, length):
    t = np.arange(int(SR * (length + 1.2))) / SR
    s = sum(np.sin(2 * np.pi * hz(note) * d * h * t + p) / h ** 2.1
            for d, p in ((0.9965, 0), (1.0035, 2), (1, 4)) for h in range(1, 6))
    return s * np.minimum(1, t / 0.7) * np.minimum(1, np.maximum(0, (length + 1.2 - t) / 1.2))


def pluck(note):
    t = np.arange(int(SR * 0.9)) / SR
    f = hz(note)
    return (np.sin(2 * np.pi * f * t + 1.6 * np.sin(2 * np.pi * f * 2 * t) * np.exp(-t * 14)) * np.exp(-t * 6.5)
            * np.minimum(1, t / 0.003))


def bass(note, length):
    t = np.arange(int(SR * length)) / SR
    return np.tanh(1.5 * (np.sin(2 * np.pi * hz(note) * t) + 0.3 * np.sin(4 * np.pi * hz(note) * t))) \
        * np.minimum(1, t / 0.01) * np.minimum(1, (length - t) / 0.05)


tk = np.arange(int(SR * 0.32)) / SR
kick = np.sin(2 * np.pi * (48 * tk + 6.5 * (1 - np.exp(-tk * 32)))) * np.exp(-tk * 11)
th = np.arange(int(SR * 0.06)) / SR
hat = np.diff(rng.standard_normal(len(th) + 1)) * np.exp(-th * 75)
tc = np.arange(int(SR * 0.22)) / SR
noise = np.convolve(rng.standard_normal(len(tc) + 1), [0.5, 0.5], "valid")
clap = (noise - np.convolve(noise, np.ones(24) / 24, "same")) * np.exp(-tc * 24)

# D  A/C#  Bm  G, two bars each
CHORDS = [(38, (62, 66, 69, 76)), (37, (61, 64, 69, 73)), (35, (62, 66, 71, 74)), (31, (62, 67, 71, 74))]
ARP = (0, 2, 1, 3, 2, 1, 3, 2)
for bar in range(BARS):
    start = bar * 4 * BEAT
    root, notes = CHORDS[(bar // 2) % 4]
    calm = bar % 32 in (24, 25, 26, 27)  # a breather before the last lift
    if bar % 2 == 0:
        for k, n in enumerate(notes):
            put(wet, start, pad(n - 12, 8 * BEAT), (k - 1.5) * 0.45, 0.05)
    if bar >= 2:
        for k in range(8):
            n = notes[ARP[k]] + (12 if bar >= 16 and k in (3, 6) else 0)
            put(wet, start + k * BEAT / 2, pluck(n), 0.5 * (-1) ** k, 0.13 * (1 if k % 4 == 0 else 0.7))
    if bar >= 4 and not calm:
        for k in (0, 1.5, 2, 3.5):
            put(dry, start + k * BEAT, bass(root, BEAT * 0.5), 0, 0.2)
        for k in range(4):
            at = start + k * BEAT
            put(dry, at, kick, 0, 0.5)
            i = int(at * SR)
            shape = 1 - 0.45 * np.exp(-np.arange(int(SR * BEAT)) / SR * 9)
            duck[i:i + len(shape)] = np.minimum(duck[i:i + len(shape)], shape[:N - i])
    if bar >= 8 and not calm:
        for k in range(8):
            put(dry, start + (k + 0.5 * (k % 2) * 0.08) * BEAT / 2, hat, 0.2, 0.035 if k % 2 else 0.016)
        for k in (1, 3):
            put(wet, start + k * BEAT, clap, 0, 0.09)

ir_t = np.arange(int(SR * 1.8)) / SR
size = 1 << int(np.ceil(np.log2(N + len(ir_t))))
mix = dry.copy()
for c in range(2):
    ir = rng.standard_normal(len(ir_t)) * np.exp(-ir_t * 3.6)
    ir = np.convolve(ir, np.ones(6) / 6, "same")
    room = np.fft.irfft(np.fft.rfft(wet[:, c], size) * np.fft.rfft(ir / np.sqrt((ir ** 2).sum()), size), size)[:N]
    mix[:, c] += (wet[:, c] + 0.38 * room) * duck
mix = np.tanh(mix / np.percentile(np.abs(mix), 99.7) * 0.75)
fade = int(SR * 0.05)
mix[:fade] *= np.linspace(0, 1, fade)[:, None]

out = Path(__file__).parent / "assets"
with wave.open(str(out / "music.wav"), "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((mix * 32000).astype("<i2").tobytes())
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out / "music.wav", "-af", "loudnorm=I=-17:TP=-1.5", "-ar", "44100", "-c:a", "aac",
                "-b:a", "160k", out / "music.m4a"], check=True)
(out / "music.wav").unlink()
