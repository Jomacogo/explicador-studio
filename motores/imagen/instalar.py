"""Instala el motor de dibujo: ComfyUI (versión fija) con torch para tarjetas NVIDIA, en su propio entorno.

    python -m motores.imagen.instalar [--modelos <carpeta models de un ComfyUI que ya tengas>]

Baja los modelos de la calidad elegida que falten. Con --modelos no se baja ninguno: ComfyUI los lee de esa carpeta
(extra_model_paths.yaml), que nunca se cambia.
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import yaml

from motor.config import Config, cargar
from motores import comun, perfiles

COMFY_VERSION = "v0.43.0"
URL_COMFY = f"https://github.com/Comfy-Org/ComfyUI/archive/refs/tags/{COMFY_VERSION}.zip"
INDICE_TORCH = "https://download.pytorch.org/whl/cu128"
TORCH = ["torch==2.11.0", "torchvision", "torchaudio"]
REQUISITOS_ROCM = Path(__file__).resolve().parent / "requisitos-rocm.txt"


def extra_model_paths(carpetas: list[Path]) -> str:
    """Dónde busca ComfyUI los modelos: la carpeta del programa y, si la hay, la que la persona ya tenía."""
    tipos = {k: k for k in ("diffusion_models", "text_encoders", "vae", "checkpoints", "loras")}
    return yaml.safe_dump({f"explicador{i or ''}": {"base_path": str(Path(c)), **tipos} for i, c in enumerate(carpetas)},
                          allow_unicode=True, sort_keys=False)


def carpeta_propia(cfg: Config) -> Path:
    return cfg.programa / "modelos" / "comfy"


def carpetas_modelos(cfg: Config) -> list[Path]:
    """La carpeta de modelos del programa y las que ya estaban apuntadas en extra_model_paths.yaml."""
    f = cfg.comfy_dir / "extra_model_paths.yaml"
    try:
        y = yaml.safe_load(f.read_text("utf-8")) if f.exists() else {}
    except yaml.YAMLError:
        y = {}
    otras = [Path(e["base_path"]) for e in (y or {}).values() if isinstance(e, dict) and e.get("base_path")]
    return [carpeta_propia(cfg), *(c for c in otras if c != carpeta_propia(cfg))]


def _venv(cfg: Config) -> Path:
    return cfg.programa / "motores" / "imagen" / ".venv"


def _bajar_comfy(cfg: Config) -> None:
    with comun.armar_en(cfg.programa) as tmp:
        z = comun.bajar(URL_COMFY, tmp / f"ComfyUI-{COMFY_VERSION}.zip", nombre="ComfyUI")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(tmp)
        comun.poner(next(p for p in tmp.iterdir() if p.is_dir() and (p / "main.py").exists()), cfg.comfy_dir)


def huella(cfg: Config) -> str:
    torch = [REQUISITOS_ROCM.read_text(encoding="utf-8")] if cfg.tarjeta == "amd" else TORCH
    return comun.huella(COMFY_VERSION, *torch, (cfg.comfy_dir / "requirements.txt").read_text(encoding="utf-8"))


def entorno_listo(cfg: Config) -> bool:
    """ComfyUI y su entorno quedaron completos para la tarjeta de `cfg`."""
    if not (cfg.comfy_dir / "main.py").exists():
        return False
    if Path(cfg.comfy_python) != comun.python_de_venv(_venv(cfg)):   # uno propio, puesto a mano en los ajustes
        return Path(cfg.comfy_python).exists()
    try:
        return comun.entorno_listo(_venv(cfg), huella(cfg))
    except OSError:
        return False


def _carpeta_gguf(cfg: Config) -> Path:
    return cfg.comfy_dir / "custom_nodes" / "ComfyUI-GGUF"


def hay_nodo_gguf(cfg: Config) -> bool:
    return (_carpeta_gguf(cfg) / "nodes.py").exists()


def _nodo_gguf(cfg: Config, py: Path) -> None:
    """El cargador de modelos .gguf (ComfyUI-GGUF): solo lo usan AMD y los niveles con menos memoria."""
    destino = _carpeta_gguf(cfg)
    if hay_nodo_gguf(cfg):
        return
    n = perfiles.nodo_gguf()
    with comun.armar_en(cfg.programa) as tmp:
        z = comun.bajar(n["url"], tmp / "ComfyUI-GGUF.zip", sha256=n["sha256"], nombre="ComfyUI-GGUF")
        with zipfile.ZipFile(z) as zf:
            zf.extractall(tmp)
        comun.uv("pip", "install", "--python", str(py), *n["requisitos"])
        # al final: si algo falla antes, la próxima vez se repite entero
        comun.poner(next(p for p in tmp.iterdir() if p.is_dir() and (p / "nodes.py").exists()), destino)


def _modelos(cfg: Config, carpetas: list[Path]) -> None:
    faltan = set(perfiles.faltan_dibujo(cfg, carpetas))
    for a in perfiles.archivos_dibujo(cfg.dibujos_calidad, cfg.tarjeta):
        if a["nombre"] in faltan:
            comun.bajar(a["url"], carpeta_propia(cfg) / a["carpeta"] / a["nombre"], sha256=a["sha256"], bytes_=a["bytes"],
                        nombre=a["nombre"])


def instalar(cfg: Config, modelos_existentes: Path | None = None) -> None:
    if not cfg.comfy_dir.absolute().is_relative_to(cfg.programa.absolute()):
        raise RuntimeError(f"En tus ajustes hay un ComfyUI puesto a mano ({cfg.comfy_dir}) y no lo toco. Para usar el del programa, "
                           "quita «comfy_dir» de ajustes.json y vuelve a darle a Instalar.")
    carpetas = carpetas_modelos(cfg)
    if modelos_existentes:
        mios = Path(modelos_existentes)
        if faltan := perfiles.faltan_dibujo(cfg, [mios]):
            raise RuntimeError(f"En esa carpeta no están: {', '.join(faltan)}.")
        carpetas = [carpeta_propia(cfg), mios]
    venv = _venv(cfg)
    py = comun.python_de_venv(venv)
    amd = cfg.tarjeta == "amd"
    if not (cfg.comfy_dir / "main.py").exists():
        print(f"Bajando ComfyUI {COMFY_VERSION}…", flush=True)
        _bajar_comfy(cfg)
    req = cfg.comfy_dir / "requirements.txt"
    h = huella(cfg)
    if not comun.entorno_listo(venv, h):  # una instalación cortada (sin red, sin espacio) se retoma aquí
        print(f"Instalando el entorno del motor de dibujo (torch para {'AMD' if amd else 'NVIDIA'}, unos 3 GB)…", flush=True)
        if not py.exists():
            comun.uv("venv", "--python", "3.12", "--managed-python", str(venv))  # nunca el Python de la Microsoft Store
        if amd:
            comun.uv("pip", "install", "--python", str(py), "-r", str(REQUISITOS_ROCM))
        else:
            comun.uv("pip", "install", "--python", str(py), *TORCH, "--index-url", INDICE_TORCH)
        comun.uv("pip", "install", "--python", str(py), "-r", str(req))
        comun.marcar_listo(venv, h)
    if perfiles.usa_gguf(cfg.dibujos_calidad, cfg.tarjeta):
        _nodo_gguf(cfg, py)
    (cfg.comfy_dir / "extra_model_paths.yaml").write_text(extra_model_paths(carpetas), "utf-8")
    _modelos(cfg, carpetas)
    print("Motor de dibujo listo.", flush=True)


def main(argv: list[str]) -> int:
    modelos = Path(argv[argv.index("--modelos") + 1]) if "--modelos" in argv else None
    instalar(cargar(), modelos)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
