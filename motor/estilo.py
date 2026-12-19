"""Estilos: una carpeta autocontenida con todo lo que define cómo se ve y suena un video.

    tema.json            colores, letra, fondos, estilo y presentador para los prompts, voz, miniatura
    estilo/<ref>.png     fotogramas de referencia para el dibujo
    narrador/<pose>.png  las 6 poses del presentador + medidas.json
    fonts/               letras (+ OFL.txt)
    voz/<voz>.wav|mp3    voz de referencia + <voz>.txt con lo que dice
    ejemplo/guion.yaml   guion de referencia para Claude
    muestra.jpg          imagen para el selector
"""
from __future__ import annotations

import json
from pathlib import Path

from .config import Config
from .narrador import POSES

REPO_ESTILOS = Path(__file__).resolve().parent.parent / "estilos"
CLAVES = ["nombre", "fuente_archivo", "colores", "fondos", "rotacion", "estilo", "narrador", "ref_narrador",
          "ref_defecto", "voz", "miniatura"]


def _disponibles(cfg: Config) -> list[str]:
    carpetas = [cfg.datos / "estilos", REPO_ESTILOS]
    return sorted({p.name for c in carpetas if c.is_dir() for p in c.iterdir() if (p / "tema.json").exists()})


def buscar(nombre_o_ruta: str, cfg: Config) -> Path:
    """Una ruta existente; si no, un estilo propio (datos/estilos); si no, uno de los incluidos."""
    ruta = Path(nombre_o_ruta)
    if ruta.is_dir() and (ruta.is_absolute() or len(ruta.parts) > 1):
        return ruta
    for base in (cfg.datos / "estilos", REPO_ESTILOS):
        if (base / nombre_o_ruta).is_dir():
            return base / nombre_o_ruta
    raise FileNotFoundError(f"No encuentro el estilo «{nombre_o_ruta}». Hay: {', '.join(_disponibles(cfg))}")


def leer_tema(estilo_dir: Path) -> dict:
    estilo_dir = Path(estilo_dir)
    t = json.loads((estilo_dir / "tema.json").read_text(encoding="utf-8"))
    t["fuente_url"] = (estilo_dir / "fonts" / t["fuente_archivo"]).resolve().as_uri()
    return t


def _fuentes(t: dict) -> list[str]:
    m = t.get("miniatura") or {}
    return list(dict.fromkeys([t["fuente_archivo"], *(m[k] for k in ("fuente", "fuente_etiqueta") if m.get(k))]))


def validar(estilo_dir: Path) -> list[str]:
    """Lo que le falta al estilo para poder hacer un video, en palabras simples. Vacío = completo."""
    d = Path(estilo_dir)
    if not (d / "tema.json").exists():
        return ["falta tema.json"]
    t = json.loads((d / "tema.json").read_text(encoding="utf-8"))
    falta = [f"a tema.json le falta «{k}»" for k in CLAVES if k not in t]
    if falta:
        return falta
    for r in dict.fromkeys(t["ref_narrador"] + t["ref_defecto"]):
        if not (d / "estilo" / f"{r}.png").exists():
            falta.append(f"falta la imagen de referencia «{r}» (estilo/{r}.png)")
    for p in POSES:
        if not (d / "narrador" / f"{p}.png").exists():
            falta.append(f"falta la pose del presentador «{p}» (narrador/{p}.png)")
    med = d / "narrador" / "medidas.json"
    if not med.exists():
        falta.append("faltan las medidas del presentador (narrador/medidas.json)")
    else:
        sin = [p for p in POSES if p not in json.loads(med.read_text(encoding="utf-8"))]
        if sin:
            falta.append(f"narrador/medidas.json no tiene: {', '.join(sin)}")
    for f in _fuentes(t):
        if not (d / "fonts" / f).exists():
            falta.append(f"falta la letra «{f}» (fonts/{f})")
    if not any((d / "voz" / f"{t['voz']}{ext}").exists() for ext in (".wav", ".mp3")):
        falta.append(f"falta la voz «{t['voz']}» (voz/{t['voz']}.wav o .mp3)")
    elif not (d / "voz" / f"{t['voz']}.txt").exists():
        falta.append(f"falta el texto de la voz (voz/{t['voz']}.txt)")
    for f, que in (("ejemplo/guion.yaml", "el guion de ejemplo"), ("muestra.jpg", "la imagen de muestra")):
        if not (d / f).exists():
            falta.append(f"falta {que} ({f})")
    return falta
