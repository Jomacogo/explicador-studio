"""Instala el motor de voz (Qwen3-TTS + faster-whisper) en su propio entorno.

    python -m motores.voz.instalar [--hf <carpeta de modelos de Hugging Face que ya tengas>]

Baja los modelos de la voz elegida que falten. Con --hf no se copian: el aplicativo los lee de esa carpeta.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from motor.config import Config, cambiar, cargar
from motores import comun, perfiles

REQUISITOS = Path(__file__).resolve().parent / "requisitos-cuda.txt"
REQUISITOS_ROCM = Path(__file__).resolve().parent / "requisitos-rocm.txt"
BAJAR = Path(__file__).resolve().parent / "bajar_modelos.py"
INDICE_TORCH = "https://download.pytorch.org/whl/cu128"
CADA_S = 2.0
MB = comun.MB


def _venv(cfg: Config) -> Path:
    return cfg.programa / "motores" / "voz" / ".venv"


def _requisitos(cfg: Config) -> Path:
    return REQUISITOS_ROCM if cfg.tarjeta == "amd" else REQUISITOS


def huella(cfg: Config) -> str:
    return comun.huella(_requisitos(cfg).read_text(encoding="utf-8"))


def entorno_listo(cfg: Config) -> bool:
    """El entorno de la voz quedó completo para la tarjeta de `cfg`."""
    if Path(cfg.voz_python) != comun.python_de_venv(_venv(cfg)):   # uno propio, puesto a mano en los ajustes
        return Path(cfg.voz_python).exists()
    return comun.entorno_listo(_venv(cfg), huella(cfg))


def _pesa(carpeta: Path) -> int:
    """Lo que ocupa de verdad (los enlaces de snapshots/ a blobs/ no se cuentan dos veces)."""
    total = 0
    for f in carpeta.rglob("*"):
        try:
            if f.is_file() and not f.is_symlink():
                total += f.stat().st_size
        except OSError:   # un archivo a medias que se acaba de renombrar
            continue
    return total


def bajar_modelos(cfg: Config, py: Path) -> None:
    """Los modelos de la voz elegida que falten, con su avance según lo que crece la carpeta."""
    faltan = set(perfiles.faltan_voz(cfg))
    modelos = [m for m in perfiles.modelos_voz(cfg.voz_modelo) if m["repo"].split("/")[-1] in faltan]
    if not modelos:
        return
    carpetas = [perfiles.carpeta_hf(cfg.hf_home, m["repo"]) for m in modelos]
    total = sum(m["bytes"] for m in modelos)
    env = {**os.environ, "HF_HOME": str(cfg.hf_home), "HF_HUB_DISABLE_PROGRESS_BARS": "1", "HF_HUB_DISABLE_TELEMETRY": "1",
           "PYTHONUTF8": "1"}
    env.pop("HF_HUB_OFFLINE", None)
    Path(cfg.hf_home).mkdir(parents=True, exist_ok=True)
    p = subprocess.Popen([str(py), "-u", str(BAJAR), json.dumps([[m["repo"], m["revision"]] for m in modelos])], env=env,
                         stdin=subprocess.DEVNULL, **comun.sin_ventana())
    try:
        while p.poll() is None:
            comun.avisar_descarga(sum(map(_pesa, carpetas)), total, "modelos de voz", MB)
            try:
                p.wait(CADA_S)
            except subprocess.TimeoutExpired:
                pass
    finally:
        if p.poll() is None:
            p.kill()
    if p.returncode or perfiles.faltan_voz(cfg):
        raise comun.SinBajar("Los modelos de voz no se pudieron bajar. Revisa tu conexión y vuelve a darle a Instalar: sigue donde quedó.")
    comun.avisar_descarga(total, total, "modelos de voz", MB)


def instalar(cfg: Config, hf_existente: Path | None = None) -> None:
    if hf_existente and (faltan := perfiles.faltan_voz(cfg, Path(hf_existente))):
        raise RuntimeError(f"En esa carpeta no están: {', '.join(faltan)}.")
    venv, requisitos = _venv(cfg), _requisitos(cfg)
    py = comun.python_de_venv(venv)
    h = huella(cfg)
    if not comun.entorno_listo(venv, h):  # una instalación cortada (sin red, sin espacio) se retoma aquí
        print("Instalando el entorno del motor de voz (torch, Qwen3-TTS y Whisper, unos 5 GB)…", flush=True)
        if not py.exists():
            comun.uv("venv", "--python", "3.12", "--managed-python", str(venv))  # nunca el Python de la Microsoft Store
        indice = [] if cfg.tarjeta == "amd" else ["--extra-index-url", INDICE_TORCH, "--index-strategy", "unsafe-best-match"]
        comun.uv("pip", "install", "--python", str(py), "-r", str(requisitos), *indice)
        comun.marcar_listo(venv, h)
    if hf_existente:
        cambiar(cfg, hf_home=Path(hf_existente))   # solo eso: los demás ajustes pudieron cambiar mientras se instalaba
    bajar_modelos(cfg, py)
    print("Motor de voz listo.", flush=True)


def main(argv: list[str]) -> int:
    hf = Path(argv[argv.index("--hf") + 1]) if "--hf" in argv else None
    instalar(cargar(), hf)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
