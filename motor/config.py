"""Dónde vive cada cosa y con qué opciones corren los motores.

- **programa**: motores, entornos y modelos (lo que se puede volver a bajar).
- **datos**: lo de la persona (videos, voces, estilos propios, ajustes).

Las dos carpetas se pueden cambiar con las variables EXPLICADOR_PROGRAMA y EXPLICADOR_DATOS.
Los ajustes de los motores se guardan en la sección "motores" de `<datos>/ajustes.json`.
"""
from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass, field, fields
from pathlib import Path

from . import disco

PUERTO_COMFY = 8189
RAIZ_CODIGO = Path(__file__).resolve().parent.parent  # donde está el código del programa
DANADO = "ajustes-dañado.json"  # un ajustes.json que no se pudo leer: se guarda aparte, por si la persona lo quiere
INSTALADO = ".instalado"  # lo deja el instalador junto al código: el programa vive en la carpeta de arriba


def carpeta_programa() -> Path:
    if os.environ.get("EXPLICADOR_PROGRAMA"):
        return Path(os.environ["EXPLICADOR_PROGRAMA"])
    if (RAIZ_CODIGO / INSTALADO).exists():
        return RAIZ_CODIGO.parent
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ExplicadorStudio"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ExplicadorStudio"
    return Path.home() / ".local" / "share" / "explicador-studio"


def carpeta_datos() -> Path:
    if os.environ.get("EXPLICADOR_DATOS"):
        return Path(os.environ["EXPLICADOR_DATOS"])
    return Path.home() / "Videos" / "Explicador Studio"


def _python_de(venv: Path) -> Path:
    return venv / "Scripts" / "python.exe" if sys.platform == "win32" else venv / "bin" / "python"


@dataclass
class Config:
    datos: Path
    programa: Path
    comfy_url: str = f"http://127.0.0.1:{PUERTO_COMFY}"
    comfy_dir: Path | None = None
    comfy_python: Path | None = None
    comfy_args: list[str] = field(default_factory=list)
    voz_python: Path | None = None
    hf_home: Path | None = None
    whisper: dict = field(default_factory=lambda: {"modelo": "small", "dispositivo": "cuda", "tipo": "float16"})
    voz_lote: int = 3
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"
    procesos_montaje: int = 3
    dibujos_calidad: str = "completa"   # completa | media | liviana (motores/perfiles.json)
    voz_modelo: str = "grande"          # grande (1.7B) | pequena (0.6B)
    tarjeta: str = "nvidia"             # nvidia | amd
    vram_mb: int | None = None          # memoria de la tarjeta, la anota el instalador
    vram_tope_gb: float | None = None   # para probar niveles bajos en una tarjeta grande
    fotos_archivo: bool = True          # fotos de Wikimedia Commons en los planos «archivo»

    def __post_init__(self):
        motores = self.programa / "motores"
        self.comfy_dir = self.comfy_dir or motores / "imagen" / "ComfyUI"
        self.comfy_python = self.comfy_python or _python_de(motores / "imagen" / ".venv")
        self.voz_python = self.voz_python or _python_de(motores / "voz" / ".venv")
        self.hf_home = self.hf_home or self.programa / "modelos" / "hf"


# Campos que se guardan en ajustes.json (datos y programa salen de las variables o del sistema).
_RUTAS = {"comfy_dir", "comfy_python", "voz_python", "hf_home"}
_GUARDADOS = [f.name for f in fields(Config) if f.name not in ("datos", "programa")]


apartados: set[Path] = set()   # carpetas cuyo ajustes.json se apartó en esta sesión (lo avisa la pantalla de Ajustes)


def _candado(datos: Path):
    return disco.candado(Path(datos) / "ajustes.lock")   # lo escriben el programa y el instalador, que es otro proceso


def leer_ajustes(datos: Path) -> dict:
    """Todo ajustes.json. Si está dañado se aparta como `DANADO` y se sigue con lo de fábrica: el programa siempre abre."""
    f = Path(datos) / "ajustes.json"
    d = disco.leer_json(f)
    if not isinstance(d, dict) and f.exists():
        with _candado(datos):
            d = disco.leer_json(f)   # otra vez, ya sin nadie escribiendo
            if not isinstance(d, dict) and f.exists():
                os.replace(f, f.with_name(DANADO))
                apartados.add(Path(datos))
    return d if isinstance(d, dict) else {}


def cambiar_ajustes(datos: Path, cambio: Callable[[dict], None]) -> dict:
    """Lee ajustes.json, lo cambia con `cambio(d)` y lo escribe, sin que el otro programa pise el cambio."""
    with _candado(datos):
        d = leer_ajustes(datos)
        cambio(d)
        disco.escribir(Path(datos) / "ajustes.json", json.dumps(d, ensure_ascii=False, indent=2))
        return d


def cargar(datos: Path | None = None, programa: Path | None = None) -> Config:
    datos = Path(datos) if datos else carpeta_datos()
    guardado = leer_ajustes(datos).get("motores")
    guardado = guardado if isinstance(guardado, dict) else {}
    valores = {}
    for k in _GUARDADOS:
        if k in guardado:
            valores[k] = Path(guardado[k]) if k in _RUTAS and guardado[k] else guardado[k]
    return Config(datos=datos, programa=Path(programa) if programa else carpeta_programa(), **valores)


def recargar(cfg: Config) -> None:
    """Vuelve a leer ajustes.json y cambia `cfg` en el lugar (lo comparten el servidor y la cola)."""
    nuevo = cargar(cfg.datos, cfg.programa)
    for f in fields(Config):
        if f.name != "datos":
            setattr(cfg, f.name, getattr(nuevo, f.name))


def guardar(cfg: Config) -> None:
    """Guarda solo lo que difiere de lo de fábrica, para que mover la carpeta del programa no deje rutas viejas."""
    fabrica = Config(datos=cfg.datos, programa=cfg.programa)
    motores = {k: (str(v) if isinstance(v, Path) else v)
               for k in _GUARDADOS for v in [getattr(cfg, k)] if v != getattr(fabrica, k)}
    cambiar_ajustes(cfg.datos, lambda d: d.update(motores=motores))


def cambiar(cfg: Config, **campos) -> None:
    """Cambia y guarda solo esos campos, sobre los ajustes de ahora: el servidor y el instalador escriben el mismo archivo."""
    with _candado(cfg.datos):
        ahora = cargar(cfg.datos, cfg.programa)
        for k, v in campos.items():
            setattr(ahora, k, v)
            setattr(cfg, k, v)
        guardar(ahora)
