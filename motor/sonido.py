"""Efectos originales (sintetizados aquí, sin derechos de terceros) + música propia + voz -> mezcla a -14 LUFS."""
import re
import subprocess
from pathlib import Path

import numpy as np
from scipy.signal import butter, sosfilt

from . import musica

SR = 48000
rng = np.random.default_rng(7)


def filt(x, lo=None, hi=None):
    if lo and hi:
        s = butter(2, [lo, hi], "bandpass", fs=SR, output="sos")
    elif lo:
        s = butter(2, lo, "highpass", fs=SR, output="sos")
    else:
        s = butter(2, hi, "lowpass", fs=SR, output="sos")
    return sosfilt(s, x)


def T(d):
    return np.arange(int(d * SR)) / SR


def ruido(d):
    return rng.standard_normal(int(d * SR))


def _sobre(d, sube, baja):
    t = T(d)
    return np.minimum(1, np.minimum(t / sube, (d - t) / baja))


def aire(d=0.38):
    u = T(d) / d
    return (filt(ruido(d), 300, 1200) * (1 - u) + filt(ruido(d), 1500, 5000) * u) * np.sin(np.pi * u) ** 2 * 0.5


def golpe(d=0.5, f=70):
    t = T(d)
    return np.sin(2 * np.pi * (f * t + 45 * (1 - np.exp(-t * 30)) / 30)) * np.exp(-t * 9) + filt(ruido(d), 200, 2500) * np.exp(-t * 45) * 0.5


def pop(f=520):
    t = T(0.09)
    return np.sin(2 * np.pi * (f * rng.uniform(.9, 1.12) * t + 900 * t ** 2)) * np.exp(-t * 45) * 0.7


def tic():
    return filt(ruido(0.03), 2500, 7000) * np.exp(-T(0.03) * 180)


def hierro(n=7, d=0.9):
    out = np.zeros(int(d * SR))
    for i in range(n):
        t = T(0.22)
        s = sum(np.sin(2 * np.pi * f * (1 + rng.uniform(-.04, .04)) * t) * np.exp(-t * k) for f, k in ((1870, 26), (2930, 32), (4310, 45), (980, 22)))
        p = int(i / n * (d - 0.23) * SR + rng.uniform(0, 0.03) * SR)
        out[p:p + len(t)] += s[:len(out) - p] * 0.18 * rng.uniform(.6, 1)
    return out


def monedas():
    out = np.zeros(int(0.9 * SR))
    for i in range(9):
        t = T(0.16)
        s = sum(np.sin(2 * np.pi * f * (1 + rng.uniform(-.05, .05)) * t) * np.exp(-t * 30) for f in (5200, 7900, 10400))
        p = int((i * 0.07 + rng.uniform(0, 0.04)) * SR)
        out[p:p + len(t)] += s[:len(out) - p] * 0.16
    return out


def campana():
    t = T(0.9)
    return sum(np.sin(2 * np.pi * f * t) * np.exp(-t * k) * v for f, k, v in ((880, 5, .5), (1320, 7, .3), (2640, 11, .15)))


def crujido(d=0.9):
    t = T(d)
    f = np.linspace(160, 95, len(t)) * (1 + 0.05 * np.sin(2 * np.pi * 5.3 * t))
    pulso = (np.sin(2 * np.pi * np.cumsum(f) / SR) > 0.93).astype(float)
    return filt(pulso + 0.15 * ruido(d) * pulso, 400, 2600) * np.sin(np.pi * t / d) ** 0.6 * 1.3


def rodar(d=1.5):
    t = T(d)
    return filt(ruido(d), 40, 170) * (0.6 + 0.4 * np.sin(2 * np.pi * 4.2 * t)) * _sobre(d, .15, .4) * 1.6


def agua(d=1.6):
    t = T(d)
    return filt(ruido(d), 500, 3000) * np.sin(np.pi * t / d) ** 2 * (0.7 + 0.3 * np.sin(2 * np.pi * 3 * t)) * 0.45


def viento(d=3.0):
    t = T(d)
    return filt(ruido(d), 250, 700) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.45 * t)) * _sobre(d, .5, .6) * 0.6


def multitud(d=2.6):
    t = T(d)
    return filt(ruido(d), 250, 900) * (0.75 + 0.25 * np.sin(2 * np.pi * 3.1 * t)) * _sobre(d, .4, .9) * 0.55


def trueno(d=2.2):
    return filt(ruido(d), 30, 160) * np.exp(-T(d) * 1.8) * 2.4


def fuego(d=2.4):
    chisp = np.where(rng.random(int(d * SR)) > 0.9996, rng.standard_normal(int(d * SR)) * 9, 0)
    return (filt(ruido(d), 120, 500) * 0.3 + filt(chisp, 900, 6000) * 0.25) * _sobre(d, .3, .6)


SONIDOS = {k: f for k, f in globals().items() if k in
           {"aire", "golpe", "pop", "tic", "hierro", "monedas", "campana", "crujido", "rodar", "agua", "viento", "multitud", "trueno", "fuego"}}


def _lufs(wav, ffmpeg="ffmpeg"):
    r = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", str(wav), "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


def _nivelar(entrada, salida, meta=-14.0, ffmpeg="ffmpeg"):
    """Lleva la mezcla a -14 LUFS medidos (loudnorm en una pasada se quedaba en -16). El limitador evita que sature."""
    g = meta - _lufs(entrada, ffmpeg)
    for _ in range(3):
        subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(entrada), "-af",
                        f"volume={g:.2f}dB,aresample=192000,alimiter=limit=0.82:attack=4:release=60:level=disabled,aresample=48000", "-c:a", "pcm_s16le", str(salida)], check=True)
        falta = meta - _lufs(salida, ffmpeg)
        if abs(falta) < 0.3:
            break
        g += falta
    Path(entrada).unlink()


def mezclar(voz, eventos, total, salida, vertical=False, vol_musica=0.10, ffmpeg="ffmpeg"):
    """eventos: [{s: nombre, t: segundo, v: volumen}]."""
    ef, ult = np.zeros(int((total + 4) * SR)), {}
    for e in sorted(eventos, key=lambda e: e["t"]):
        if e["t"] - ult.get(e["s"], -9) < 0.05:  # dos iguales a la vez suenan a error
            continue
        ult[e["s"]] = e["t"]
        x = SONIDOS[e["s"]]() * e["v"]
        a = int(max(e["t"], 0) * SR)
        ef[a:a + len(x)] += x[:len(ef) - a]
    ef = np.tanh(ef[:int(total * SR)] * 0.8)
    ef *= 0.5 / max(np.abs(ef).max(), 1e-6)
    d = Path(salida).parent
    import wave
    with wave.open(str(d / "efectos.wav"), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(SR)
        w.writeframes((ef * 32767).astype(np.int16).tobytes())
    musica.generar(d / "musica.wav", total + 1, semilla=sum(map(ord, Path(salida).parent.parent.name + d.name)) % 997)
    subprocess.run([ffmpeg, "-loglevel", "error", "-y", "-i", str(voz), "-i", str(d / "musica.wav"), "-i", str(d / "efectos.wav"), "-filter_complex",
                    "[0:a]aresample=48000,aformat=channel_layouts=mono,highpass=f=65,acompressor=threshold=-20dB:ratio=2.5:attack=8:release=120,"
                    "equalizer=f=3200:t=q:w=1.2:g=1.5,loudnorm=I=-16:TP=-2:LRA=9,aresample=48000,apad,asplit=2[v][llave];"
                    f"[1:a]aresample=48000,aformat=channel_layouts=mono,volume={vol_musica * (1.25 if vertical else 1)},afade=t=out:st={max(total - 1.5, 0)}:d=1.5[m];"
                    "[2:a]volume=0.42[e];[m][e]amix=inputs=2:normalize=0[fondo];"
                    "[fondo][llave]sidechaincompress=threshold=0.05:ratio=2.5:attack=15:release=250[f2];"
                    f"[v][f2]amix=inputs=2:normalize=0,atrim=0:{total}",
                    "-ar", "48000", "-ac", "2", "-c:a", "pcm_f32le", str(d / "sin_nivel.wav")], check=True)
    _nivelar(d / "sin_nivel.wav", salida, ffmpeg=ffmpeg)


if __name__ == "__main__":
    for k, f in SONIDOS.items():
        x = f()
        print(f"{k:9} {len(x) / SR:.2f}s pico {np.abs(x).max():.2f} {'MAL' if not np.isfinite(x).all() else ''}")
