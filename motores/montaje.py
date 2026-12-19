"""Lo que necesita el montaje: ffmpeg (para el video y el sonido) y Chromium (dibuja cada fotograma).

Van dentro de la carpeta del programa: no tocan el ffmpeg ni el navegador que la persona ya tenga.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

from motor.config import Config
from motores import comun

# Compilación «essentials» de gyan.dev para Windows de 64 bits. Licencia GPL v3 (lleva x264); ver AVISOS.md.
FFMPEG = {"url": "https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/ffmpeg-9.0.2-essentials_build.zip",
          "bytes": 114768076, "sha256": "60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba"}
_AVANCE = re.compile(r"(\d+)% of ([\d.]+) MiB")


def carpeta_navegador(cfg: Config) -> Path:
    return cfg.programa / "navegador"


def carpeta_chromium(carpeta: Path) -> Path:
    """Dónde queda el Chromium que pide esta versión de Playwright (cada versión pide el suyo)."""
    import playwright
    f = Path(playwright.__file__).parent / "driver" / "package" / "browsers.json"
    rev = next(n["revision"] for n in json.loads(f.read_text("utf-8"))["browsers"] if n["name"] == "chromium-headless-shell")
    return Path(carpeta) / f"chromium_headless_shell-{rev}"


def hay_chromium(carpeta: Path) -> bool:
    """Playwright deja INSTALLATION_COMPLETE en cada navegador que terminó de bajar."""
    return (carpeta_chromium(carpeta) / "INSTALLATION_COMPLETE").exists()


def _bajar_ffmpeg(cfg: Config) -> Path:
    destino = cfg.programa / "herramientas" / "ffmpeg"
    if not (destino / "bin" / "ffmpeg.exe").exists():
        with comun.armar_en(cfg.programa) as tmp:
            z = comun.bajar(FFMPEG["url"], tmp / "ffmpeg.zip", sha256=FFMPEG["sha256"], bytes_=FFMPEG["bytes"],
                            nombre="ffmpeg")
            with zipfile.ZipFile(z) as zf:
                zf.extractall(tmp)
            comun.poner(next(p for p in tmp.iterdir() if (p / "bin" / "ffmpeg.exe").exists()), destino)
    return destino / "bin"


def bajar_chromium(carpeta: Path) -> None:
    env = {**os.environ, "PLAYWRIGHT_BROWSERS_PATH": str(carpeta)}
    p = subprocess.Popen([sys.executable, "-m", "playwright", "install", "chromium"], env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                         **comun.sin_ventana())
    for linea in p.stdout:
        if m := _AVANCE.search(linea):
            total = round(float(m[2]) * 2**20)
            comun.avisar_descarga(total * int(m[1]) // 100, total, "Chromium")
        elif linea.strip():
            print(linea.rstrip(), flush=True)
    if p.wait():
        raise comun.SinBajar("No se pudo bajar Chromium. Revisa tu conexión y vuelve a darle a Instalar.")


def instalar(cfg: Config) -> None:
    if sys.platform == "win32":
        bin_ = _bajar_ffmpeg(cfg)
        cfg.ffmpeg, cfg.ffprobe = str(bin_ / "ffmpeg.exe"), str(bin_ / "ffprobe.exe")
    if not hay_chromium(carpeta_navegador(cfg)):
        bajar_chromium(carpeta_navegador(cfg))
    print("Montaje listo.", flush=True)
