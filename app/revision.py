"""Revisar (dos capturas por plano, con su texto) y Listo (las variantes de miniatura y cuál es la principal)."""
from __future__ import annotations

import os
import re
import shutil

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import proyectos
from motor.config import Config

VARIANTE = re.compile(r"miniatura_v(\d+)\.png")


def capturas(cfg: Config, id: str) -> list[dict]:
    c = proyectos.carpeta(cfg, id)
    g = proyectos._json(c / "guion.json")
    if not isinstance(g, dict):
        return []
    sal = []
    for bloque, w, es in proyectos._partes(c, g):
        for n, e in enumerate(es, 1):
            ims = [w / "capturas" / f"p{n:03d}_{k}.jpg" for k in (1, 2)]
            sal.append({"bloque": bloque, "n": n, "t": e.get("t", ""),
                        "imagenes": [i.relative_to(c).as_posix() for i in ims if i.exists()]})
    return sal


def miniaturas(cfg: Config, id: str) -> list[dict]:
    c = proyectos.carpeta(cfg, id)
    variantes = sorted((int(m[1]), f.name) for f in c.glob("miniatura_v*.png") if (m := VARIANTE.fullmatch(f.name)))
    return [{"archivo": n} for n in (["miniatura.png"] if (c / "miniatura.png").exists() else []) + [n for _, n in variantes]]


def elegir_miniatura(cfg: Config, id: str, archivo: str) -> list[dict]:
    """La variante elegida pasa a ser miniatura.png (la que usan el paquete y la subida) y la de antes ocupa su lugar."""
    c = proyectos.carpeta(cfg, id)
    if not VARIANTE.fullmatch(archivo or "") or not (c / archivo).is_file():
        raise ValueError(f"«{archivo}» no es una de las miniaturas de este video.")
    principal, otra = c / "miniatura.png", c / archivo
    if principal.exists():
        tmp = c / f".miniatura-{os.getpid()}.tmp"
        shutil.copy2(principal, tmp)
        os.replace(otra, principal)   # miniatura.png nunca deja de existir
        os.replace(tmp, otra)
    else:
        os.replace(otra, principal)
    return miniaturas(cfg, id)


router = APIRouter()


class Archivo(BaseModel):
    archivo: str


def _huella_miniatura(c: Path) -> str | None:
    """Huella de la sección «miniatura:» de guion.yaml (lo que dicen y muestran las miniaturas)."""
    import hashlib
    import json as _json
    import yaml
    try:
        d = yaml.safe_load((c / "guion.yaml").read_text("utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    m = d.get("miniatura") if isinstance(d, dict) else None
    if m is None:
        return None
    return hashlib.sha1(_json.dumps(m, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()


def _huella_json(c: Path) -> Path:
    return c / "trabajo" / "miniatura.huella"


def anotar_miniatura(c: Path, solo_si_falta: bool = False) -> None:
    """Las miniaturas que hay se hicieron con el texto de ahora."""
    f = _huella_json(c)
    if solo_si_falta and f.exists():
        return
    if (h := _huella_miniatura(c)) is not None:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(h, "utf-8")


def miniatura_vieja(c: Path) -> bool:
    """¿Cambió el texto de la miniatura desde que se hicieron? (sin huella guardada no se sabe: no)."""
    f = _huella_json(c)
    if not (c / "miniatura.png").exists() or not f.exists():
        return False
    h = _huella_miniatura(c)
    return h is not None and f.read_text("utf-8").strip() != h


@router.get("/api/proyectos/{id}/revision")
def ver_capturas(request: Request, id: str):
    return capturas(request.app.state.cfg, id)


@router.get("/api/proyectos/{id}/miniaturas")
def ver_miniaturas(request: Request, id: str):
    return miniaturas(request.app.state.cfg, id)


@router.put("/api/proyectos/{id}/miniatura")
def cambiar_miniatura(request: Request, id: str, datos: Archivo):
    try:
        r = elegir_miniatura(request.app.state.cfg, id, datos.archivo)
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 422)
    proyectos.marcar_a_mano(request.app.state.cfg, id, miniatura=True)
    return r
