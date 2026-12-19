"""Biblioteca: una tarjeta por video de `<datos>/videos`, aguantando carpetas tocadas a mano.

Nunca se cae por un JSON roto o una carpeta a medias: muestra lo que puede. Las duraciones salen de
ffprobe y se guardan en `<carpeta>/trabajo/duraciones.json` (por nombre, tamaño y fecha).
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Request

from app import proyectos
from motor.config import Config
from motor.paquetes import limpio

log = logging.getLogger("explicador.biblioteca")

SHORT = re.compile(r"short(\d+)\.mp4")
PAQUETE_SHORT = re.compile(r"paquete_short(\d+)\.json")
SIN_VENTANA = 0x08000000


def _ffprobe(cfg: Config, ruta: Path) -> float:
    extra = {"creationflags": SIN_VENTANA} if sys.platform == "win32" else {}
    out = subprocess.run([cfg.ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1",
                          str(ruta)], capture_output=True, text=True, timeout=30, **extra)
    return float(out.stdout.strip())


def duracion(cfg: Config, mp4: Path) -> float | None:
    cache_f = mp4.parent / "trabajo" / "duraciones.json"
    cache = proyectos._json(cache_f)
    cache = cache if isinstance(cache, dict) else {}
    try:
        st = mp4.stat()
    except OSError:
        return None
    clave = {"tam": st.st_size, "fecha": st.st_mtime_ns}
    previo = cache.get(mp4.name)
    if isinstance(previo, dict) and {k: previo.get(k) for k in clave} == clave:
        return previo.get("s")
    try:
        s = round(_ffprobe(cfg, mp4), 2)
    except (OSError, ValueError, subprocess.SubprocessError):
        s = None
    cache[mp4.name] = {**clave, "s": s}
    try:
        cache_f.parent.mkdir(parents=True, exist_ok=True)
        cache_f.write_text(json.dumps(cache, ensure_ascii=False), "utf-8")
    except OSError:
        pass
    return s


def _videos_de(c: Path, titulo_guion: str | None) -> tuple[Path | None, list[tuple[int, Path]]]:
    """(largo, [(k, shortk.mp4)]) de la raíz de la carpeta."""
    mp4s = [f for f in c.glob("*.mp4") if f.is_file()]
    shorts = sorted((int(m[1]), f) for f in mp4s if (m := SHORT.fullmatch(f.name)))
    otros = [f for f in mp4s if not SHORT.fullmatch(f.name)]
    preferido = c / (limpio(titulo_guion) + ".mp4") if titulo_guion else None
    largo = preferido if preferido in otros else max(otros, key=lambda f: f.stat().st_mtime, default=None)
    return largo, shorts


def _titulo_guion(g: dict | None) -> str | None:
    t = (g or {}).get("titulo")
    return t if isinstance(t, str) else None


def _datos(c: Path) -> tuple[dict | None, dict | None, dict | None]:
    p, g, pq = (proyectos._json(c / n) for n in ("proyecto.json", "guion.json", "paquete_largo.json"))
    return (p if isinstance(p, dict) else None, g if isinstance(g, dict) else None, pq if isinstance(pq, dict) else None)


def _titulo(c: Path, p, g, pq, largo: Path | None) -> str:
    for t in ((pq or {}).get("titulo"), (g or {}).get("titulo"), (p or {}).get("tema"), largo.stem if largo else None):
        if isinstance(t, str) and t.strip():
            return t.strip()
    return c.name


def _fecha(c: Path, p) -> str:
    creado = (p or {}).get("creado")
    if isinstance(creado, str) and re.match(r"\d{4}-\d{2}-\d{2}", creado):
        return creado[:10]
    return date.fromtimestamp(c.stat().st_mtime).isoformat()


def _haciendose(cola, id: str) -> dict | None:
    t = cola.de_proyecto(id) if cola is not None else None
    if t is None or t.estado not in ("en_cola", "corriendo"):
        return None
    p = t.progreso or {}
    porcentaje = round(100 * p["hecho"] / p["total"]) if p.get("total") else 0
    return {"porcentaje": max(0, min(100, porcentaje)), "fase": p.get("fase") or t.tipo}


def lista(cfg: Config, cola) -> list[dict]:
    base = proyectos.videos(cfg)
    if not base.is_dir():
        return []
    sal = []
    for c in base.iterdir():
        try:
            if not c.is_dir() or c.name.startswith("."):
                continue
            p, g, pq = _datos(c)
            largo, shorts = _videos_de(c, _titulo_guion(g))
            if p is None and not (c / "guion.json").exists() and not largo and not shorts:
                continue  # vacía o ajena
            principal = largo or (shorts[0][1] if shorts else None)
            sal.append({"id": c.name, "titulo": _titulo(c, p, g, pq, largo),
                        "tipo": "largo" if largo else "short" if shorts else None, "shorts": len(shorts),
                        "duracion": duracion(cfg, principal) if principal else None, "fecha": _fecha(c, p),
                        "estilo": (p or {}).get("estilo"),
                        "miniatura": "miniatura.png" if (c / "miniatura.png").is_file() else None,
                        "haciendose": _haciendose(cola, c.name), "_orden": c.stat().st_mtime})
        except OSError:  # carpeta que desaparece mientras se lee
            continue
        except Exception:  # carpeta tocada a mano de una forma que no esperábamos: se salta, no tumba la lista
            log.warning("no se pudo leer la carpeta %s", c.name, exc_info=True)
            continue
    sal.sort(key=lambda x: (x["fecha"], x.pop("_orden")), reverse=True)
    return sal


def detalle(cfg: Config, id: str) -> dict:
    c = proyectos.carpeta(cfg, id)
    p, g, pq = _datos(c)
    largo, shorts = _videos_de(c, _titulo_guion(g))
    vids = ([{"nombre": "Largo", "archivo": largo.name, "duracion": duracion(cfg, largo)}] if largo else []) + [
        {"nombre": f"Short {k}", "archivo": f.name, "duracion": duracion(cfg, f)} for k, f in shorts]
    paquetes = []
    ks = sorted(int(m[1]) for x in c.glob("paquete_short*.json") if (m := PAQUETE_SHORT.fullmatch(x.name)))
    for nombre, f in [("Largo", c / "paquete_largo.json")] + [(f"Short {k}", c / f"paquete_short{k}.json") for k in ks]:
        d = proyectos._json(f)
        if isinstance(d, dict):
            et = d.get("etiquetas") or []
            paquetes.append({"nombre": nombre, "titulo": str(d.get("titulo", "")), "descripcion": str(d.get("descripcion", "")),
                             "etiquetas": [str(x) for x in et] if isinstance(et, list) else []})
    from app import automatico  # aquí para no importarse en círculo
    return {"id": id, "titulo": _titulo(c, p, g, pq, largo), "carpeta": str(c), "videos": vids,
            "sacar": automatico.para_sacar(cfg, id),
            "miniatura": "miniatura.png" if (c / "miniatura.png").is_file() else None, "paquetes": paquetes}


router = APIRouter()


@router.get("/api/biblioteca")
def ver_lista(request: Request):
    return lista(request.app.state.cfg, request.app.state.cola)


@router.get("/api/biblioteca/{id}")
def ver_detalle(request: Request, id: str):
    return detalle(request.app.state.cfg, id)
