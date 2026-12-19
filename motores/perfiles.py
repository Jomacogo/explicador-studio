"""Niveles: qué modelos usa cada calidad de dibujo y cada voz (los datos van en perfiles.json).

- Dibujos: «completa», «media» o «liviana», para tarjetas «nvidia» o «amd».
- Voz: «grande» (Qwen3-TTS 1.7B) o «pequena» (0.6B).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ARCHIVO = Path(__file__).resolve().parent / "perfiles.json"
NIVELES = ("completa", "media", "liviana")
VOCES = ("grande", "pequena")
TARJETAS = ("nvidia", "amd")
WHISPER_CPU = {"modelo": "small", "dispositivo": "cpu", "tipo": "int8"}


@lru_cache(maxsize=1)
def cargar() -> dict:
    return json.loads(ARCHIVO.read_text("utf-8"))


def _nivel(nivel: str) -> str:
    if nivel not in NIVELES:
        raise ValueError(f"Calidad de dibujos «{nivel}» desconocida; hay {', '.join(NIVELES)}.")
    return nivel


def _tarjeta(tarjeta: str) -> str:
    if tarjeta not in TARJETAS:
        raise ValueError(f"Tarjeta «{tarjeta}» desconocida; hay {', '.join(TARJETAS)}.")
    return tarjeta


def archivos_dibujo(nivel: str, tarjeta: str) -> list[dict]:
    return [dict(a) for a in cargar()["dibujos"][_nivel(nivel)][_tarjeta(tarjeta)]]


def modelos_flujo(nivel: str, tarjeta: str) -> dict:
    por = {a["carpeta"]: a["nombre"] for a in archivos_dibujo(nivel, tarjeta)}
    unet, clip = por["diffusion_models"], por["text_encoders"]
    return {"unet": unet, "unet_gguf": unet.endswith(".gguf"), "clip": clip, "clip_gguf": clip.endswith(".gguf"),
            "vae": por["vae"]}


def usa_gguf(nivel: str, tarjeta: str) -> bool:
    m = modelos_flujo(nivel, tarjeta)
    return m["unet_gguf"] or m["clip_gguf"]


def _voz(voz: str) -> dict:
    if voz not in VOCES:
        raise ValueError(f"Voz «{voz}» desconocida; hay {', '.join(VOCES)}.")
    return cargar()["voz"][voz]


def repo_voz(voz: str) -> str:
    return _voz(voz)["repo"]


def modelo_voz(voz: str) -> dict:
    return dict(_voz(voz))


def voz_extra() -> list[dict]:
    return [dict(x) for x in cargar()["voz"]["extra"]]


def modelos_voz(voz: str) -> list[dict]:
    """Todo lo que baja la voz: el modelo elegido y el que la revisa. Cada uno {"repo", "revision", "bytes"}."""
    return [modelo_voz(voz), *voz_extra()]


def carpeta_hf(hf_home: Path, repo: str) -> Path:
    return Path(hf_home) / "hub" / ("models--" + repo.replace("/", "--"))


def _completa(copia: Path, modelo: dict) -> bool:
    """La copia pesa lo que debe (una descarga a medias no cuenta)."""
    return copia.is_dir() and sum(f.stat().st_size for f in copia.rglob("*") if f.is_file()) >= 0.99 * modelo["bytes"]


def _esta_en_hf(hf_home: Path, modelo: dict) -> bool:
    copias = carpeta_hf(hf_home, modelo["repo"]) / "snapshots"
    return copias.is_dir() and any(_completa(c, modelo) for c in copias.iterdir())


def voz_sin_internet(cfg) -> bool:
    """Todo lo de la voz está en el PC (lo que se carga es «main»): no hace falta preguntarle nada a Hugging Face."""
    if whisper(cfg)["modelo"] != WHISPER_CPU["modelo"]:   # otro Whisper puesto a mano: puede que falte bajarlo
        return False
    for m in modelos_voz(cfg.voz_modelo):
        base = carpeta_hf(cfg.hf_home, m["repo"])
        try:
            if not _completa(base / "snapshots" / (base / "refs" / "main").read_text("utf-8").strip(), m):
                return False
        except OSError:
            return False
    return True


def faltan_voz(cfg, hf_home: Path | None = None) -> list[str]:
    """Los modelos de la voz elegida que no están en la carpeta de Hugging Face."""
    return [m["repo"].split("/")[-1] for m in modelos_voz(cfg.voz_modelo) if not _esta_en_hf(hf_home or cfg.hf_home, m)]


def nodo_gguf() -> dict:
    return dict(cargar()["nodo_gguf"])


def semillas(nivel: str) -> tuple[int, ...]:
    return tuple(cargar()["semillas"][_nivel(nivel)])


def tope_dibujos(nivel: str) -> int | None:
    return cargar()["tope_dibujos"].get(_nivel(nivel))


def limites(cfg) -> dict:
    """Lo que los ajustes de la persona no dejan hacer en un guion (para guion.armar)."""
    return {"fotos": cfg.fotos_archivo, "tope_dibujos": tope_dibujos(cfg.dibujos_calidad)}


def bytes_dibujo(nivel: str, tarjeta: str) -> int:
    return sum(a["bytes"] for a in archivos_dibujo(nivel, tarjeta))


def whisper(cfg) -> dict:
    """El revisor de la voz: lo que se haya guardado a mano manda; si no, al procesador con la voz pequeña o con AMD."""
    from motor.config import Config
    fabrica = Config(datos=cfg.datos, programa=cfg.programa).whisper
    if cfg.whisper != fabrica:
        return dict(cfg.whisper)
    if cfg.voz_modelo == "pequena" or cfg.tarjeta == "amd":
        return dict(WHISPER_CPU)
    return dict(fabrica)


def faltan_dibujo(cfg, carpetas: list[Path]) -> list[str]:
    """Los archivos del nivel y la tarjeta de `cfg` que no están en ninguna de las `carpetas` (carpetas «models»)."""
    return [a["nombre"] for a in archivos_dibujo(cfg.dibujos_calidad, cfg.tarjeta)
            if not any((Path(c) / a["carpeta"] / a["nombre"]).is_file() for c in carpetas)]
