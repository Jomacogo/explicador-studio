"""Instala un componente y guarda en los ajustes lo que quedó.

    python -m motores.instalar dibujos [--modelos CARPETA]   ComfyUI, su entorno y los modelos de la calidad elegida
    python -m motores.instalar voz [--hf CARPETA]            Qwen3-TTS, Whisper y sus modelos
    python -m motores.instalar montaje                       ffmpeg y Chromium
    python -m motores.instalar claude                        Claude Code, con el instalador oficial

`--tarjeta nvidia|amd` y `--vram MiB` dicen para qué tarjeta; si no vienen, se detecta. La última línea es «… listo.»
o el motivo del fallo en palabras sencillas (con código 1).
"""
from __future__ import annotations

import argparse
import errno
import shutil
import subprocess
import sys
import urllib.error
from dataclasses import fields
from pathlib import Path

from motor.config import Config, cambiar, cargar
from motores import comun, montaje

SIN_ESPACIO = "No queda espacio en el disco. Libera espacio y vuelve a darle a Instalar."
SIN_CONEXION = "Se cortó la conexión. Vuelve a darle a Instalar: sigue donde quedó."
SIN_PYTHON = "No se pudo instalar un componente de Python. Revisa tu conexión y vuelve a darle a Instalar."
POCO_GB = 5   # con menos que esto libre, lo más probable es que haya fallado por falta de espacio
SIN_CLAUDE = ("No se pudo instalar Claude Code. Instálalo desde https://docs.claude.com/es/docs/claude-code/setup "
              "y vuelve a abrir el programa.")


def instalar_claude(cfg: Config) -> None:
    from app import claude
    print("Instalando Claude Code con su instalador oficial…", flush=True)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                    "irm https://claude.ai/install.ps1 | iex"], stdin=subprocess.DEVNULL, **comun.sin_ventana())
    if not claude.estado(claude.exe_claude(), fresco=True)["instalado"]:
        raise RuntimeError(SIN_CLAUDE)
    print("Claude Code listo.", flush=True)


def _dibujos(cfg: Config, a) -> None:
    from motores.imagen.instalar import instalar
    instalar(cfg, Path(a.modelos) if a.modelos else None)


def _voz(cfg: Config, a) -> None:
    from motores.voz.instalar import instalar
    instalar(cfg, Path(a.hf) if a.hf else None)


INSTALAR = {"dibujos": _dibujos, "voz": _voz, "montaje": lambda cfg, a: montaje.instalar(cfg),
            "claude": lambda cfg, a: instalar_claude(cfg)}


def _poner_tarjeta(cfg: Config, a) -> None:
    if a.tarjeta:
        cfg.tarjeta, cfg.vram_mb = a.tarjeta, a.vram or cfg.vram_mb
        return
    from app import equipo
    r = equipo.recomendar(equipo.detectar(cfg.programa))
    if r["puede"]:
        cfg.tarjeta, cfg.vram_mb = r["marca"], r["vram_mb"]


def _guardar_cambios(antes: dict, cfg: Config) -> None:
    """Solo lo que cambió la instalación, sobre los ajustes de ahora (pudieron cambiar mientras bajaba)."""
    cambiar(cfg, **{k: getattr(cfg, k) for k, v in antes.items() if getattr(cfg, k) != v})


def _disco_lleno(cfg: Config) -> str | None:
    """uv, Playwright y Hugging Face no dicen si lo que faltó fue espacio: se mira cuánto queda en los discos que usan."""
    for d in dict.fromkeys(Path(p).absolute().anchor for p in (cfg.programa, cfg.hf_home, Path.home())):
        try:
            gb = shutil.disk_usage(d).free / 2**30
        except OSError:
            continue
        if gb < POCO_GB:
            return f"Quedan {gb:.0f} GB libres en {d} y no alcanzan. Libera espacio y vuelve a darle a Instalar: sigue donde quedó."
    return None


def _explicar(e: Exception, cfg: Config) -> str:
    if isinstance(e, OSError) and e.errno == errno.ENOSPC:
        return SIN_ESPACIO
    de_red = isinstance(e, (urllib.error.URLError, ConnectionError, TimeoutError))
    if (de_red or isinstance(e, (subprocess.CalledProcessError, comun.SinBajar))) and (lleno := _disco_lleno(cfg)):
        return lleno
    if isinstance(e, subprocess.CalledProcessError):
        return SIN_PYTHON
    if de_red:
        return SIN_CONEXION
    return str(e) or type(e).__name__


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="python -m motores.instalar", description="Instala un componente de Explicador Studio")
    p.add_argument("que", choices=list(INSTALAR))
    p.add_argument("--modelos", help="carpeta «models» de un ComfyUI que ya tengas")
    p.add_argument("--hf", help="carpeta de modelos de Hugging Face que ya tengas")
    p.add_argument("--tarjeta", choices=("nvidia", "amd"))
    p.add_argument("--vram", type=int, help="memoria de la tarjeta en MiB")
    a = p.parse_args(argv)
    cfg = cargar()
    antes = {f.name: getattr(cfg, f.name) for f in fields(Config)}
    try:
        with comun.en_el_disco_del_programa(cfg.programa):
            _poner_tarjeta(cfg, a)
            INSTALAR[a.que](cfg, a)
    except Exception as e:  # la persona ve la última línea, no un rastro de Python
        print(f"({type(e).__name__}: {e})", flush=True)
        print(_explicar(e, cfg), flush=True)
        return 1
    _guardar_cambios(antes, cfg)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
