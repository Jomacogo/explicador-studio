"""Música de fondo original (pad oscuro + piano lento), generada con numpy. Sin samples de terceros."""
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter

SR = 44100
# progresiones menores (MIDI) — tono épico/reflexivo
PROGS = [
    [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)],   # Am F C G
    [(50, 53, 57), (46, 50, 53), (53, 57, 60), (48, 52, 55)],   # Dm Bb F C
    [(52, 55, 59), (48, 52, 55), (55, 59, 62), (50, 54, 57)],   # Em C G D
]


def f(m):
    return 440 * 2 ** ((m - 69) / 12)


def lp(x, fc):
    b, a = butter(2, fc / (SR / 2))
    return lfilter(b, a, x)


def pad(freq, d, rng):
    t = np.arange(int(d * SR)) / SR
    s = np.zeros_like(t)
    for det in (-0.12, 0.0, 0.11):
        ph = rng.uniform(0, 6.28)
        fr = freq * 2 ** (det / 12)
        s += np.sin(2 * np.pi * fr * t + ph) + 0.35 * np.sin(2 * np.pi * 2 * fr * t + ph) \
            + 0.12 * np.sin(2 * np.pi * 3 * fr * t)
    a = np.minimum(1, t / 2.5) * np.minimum(1, (d - t) / 2.5)
    return s * np.clip(a, 0, 1) / 3


def piano(freq, d, v):
    t = np.arange(int(d * SR)) / SR
    s = sum(np.sin(2 * np.pi * freq * k * t) * (0.6 ** (k - 1)) for k in range(1, 6))
    return v * s * np.exp(-t * 1.6) * np.minimum(1, t / 0.005)


def generar(destino, dur, semilla=0):
    destino = Path(destino)
    rng = np.random.default_rng(semilla)
    prog = PROGS[semilla % len(PROGS)]
    bar = 8.0
    n = int((dur + bar) * SR)
    L = np.zeros(n)
    R = np.zeros(n)
    t0, k = 0.0, 0
    while t0 < dur + 1:
        ch = prog[k % len(prog)]
        i0 = int(t0 * SR)
        for m in ch:
            p = pad(f(m - 12), bar + 2.5, rng) * 0.22
            seg = slice(i0, min(n, i0 + len(p)))
            L[seg] += p[: seg.stop - seg.start] * 0.9
            R[seg] += p[: seg.stop - seg.start]
        bajo = pad(f(ch[0] - 24), bar + 2.5, rng) * 0.25
        seg = slice(i0, min(n, i0 + len(bajo)))
        L[seg] += bajo[: seg.stop - seg.start]
        R[seg] += bajo[: seg.stop - seg.start]
        # notas de piano dispersas
        for b in range(4):
            if rng.random() < 0.7:
                m = ch[rng.integers(0, 3)] + 12 * rng.integers(0, 2)
                pn = piano(f(m), 4.0, 0.10)
                j = i0 + int((b * 2 + rng.uniform(0, 0.3)) * SR)
                seg = slice(j, min(n, j + len(pn)))
                pan = rng.uniform(0.3, 0.7)
                L[seg] += pn[: seg.stop - seg.start] * (1 - pan) * 2
                R[seg] += pn[: seg.stop - seg.start] * pan * 2
        t0 += bar
        k += 1
    # reverb sencilla (ecos difusos)
    for x in (L, R):
        y = x.copy()
        for dl, g in ((0.071, 0.35), (0.113, 0.3), (0.197, 0.25), (0.311, 0.2), (0.53, 0.15)):
            d_ = int(dl * SR * rng.uniform(0.95, 1.05))
            y[d_:] += x[:-d_] * g
        x[:] = lp(y, 5000)
    st = np.stack([L, R], 1)[: int(dur * SR)]
    st /= np.abs(st).max() + 1e-9
    st *= 0.8
    destino.parent.mkdir(parents=True, exist_ok=True)
    wavfile.write(str(destino), SR, (st * 32767).astype(np.int16))
    return destino
