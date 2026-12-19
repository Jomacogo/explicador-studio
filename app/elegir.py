"""Elegir dibujos: los candidatos de cada dibujo, dónde se usa, la elección (elegidos.json) y pedir otros."""
from __future__ import annotations

import random
import threading
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import proyectos
from motor import dibujos as mdib
from motor import estilo as mestilo
from motor.config import Config


def semillas_nuevas(cands: list[int]) -> tuple[int, int]:
    m = max(cands, default=10)
    return m + 1, m + 2


def _elegidos(c: Path) -> dict:
    d = proyectos._json(c / "elegidos.json")
    return d if isinstance(d, dict) else {}


def _del_estilo(cfg: Config, estilo: str) -> tuple[dict, Path]:
    estilo_dir = proyectos._estilo_dir(cfg, estilo)
    return mestilo.leer_tema(estilo_dir), estilo_dir / "estilo"


def candidatos_de(cfg: Config, c: Path, g: dict, estilo: str) -> dict[str, list[int]]:
    tema, refs = _del_estilo(cfg, estilo)
    return mdib.candidatos(tema, g.get("dibujos", {}), g.get("formas", {}), c / "trabajo" / "dibujos", refs)


def _planos(g: dict) -> dict[str, list[dict]]:
    """Nombre final → planos donde sale (en los shorts, los de tipo escena usan su versión vertical)."""
    sal: dict[str, list[dict]] = {}
    for bloque, es, vertical in [("largo", g.get("escenas", []), False)] + [
            (f"short{k}", s.get("escenas", []), True) for k, s in enumerate(g.get("shorts", []), 1)]:
        for n, e in enumerate(es, 1):
            for nom in e.get("_dibujos", []):
                d = g.get("dibujos", {}).get(nom)
                if d is None:
                    continue
                final = nom + "__v" if vertical and d.get("tipo") == "escena" else nom
                sal.setdefault(final, []).append({"bloque": bloque, "n": n})
    return sal


def lista(cfg: Config, id: str) -> list[dict]:
    c = proyectos.carpeta(cfg, id)
    p = proyectos.leer(cfg, id)
    g = proyectos._json(c / "guion.json")
    if not isinstance(g, dict) or not p.get("estilo"):
        return []
    tema, refs = _del_estilo(cfg, p["estilo"])
    cands = mdib.candidatos(tema, g.get("dibujos", {}), g.get("formas", {}), c / "trabajo" / "dibujos", refs)
    huellas = {nombre: h for nombre, *_, h in mdib._formas(tema, g.get("dibujos", {}), g.get("formas", {}), refs)}
    elegidos, donde = _elegidos(c), _planos(g)
    crudo = c / "trabajo" / "dibujos" / "crudo"
    sal = []
    for nombre, semillas in cands.items():
        e = elegidos.get(nombre)
        elegido = e if e in semillas else (semillas[0] if len(semillas) == 1 else None)
        sal.append({"nombre": nombre, "base": nombre.removesuffix("__v"), "vertical": nombre.endswith("__v"),
                    "planos": donde.get(nombre, []),
                    "candidatos": [{"semilla": s, "archivo": (crudo / f"{nombre}_{s}_{huellas[nombre]}.png").relative_to(c).as_posix()}
                                   for s in semillas],
                    "elegido": elegido})
    return sal


def _guardar_elegidos(c: Path, d: dict) -> None:
    proyectos.escribir_json(c / "elegidos.json", d)


# Leer, cambiar y escribir elegidos.json va de una vez: dos clics seguidos llegan al servidor a la vez
# (elegir uno y «elegir el resto al azar») y ninguno debe pisar lo que escribió el otro.
_cerrojo = threading.Lock()


def guardar(cfg: Config, id: str, cambios: dict[str, int]) -> dict:
    c = proyectos.carpeta(cfg, id)
    with _cerrojo:
        cands = {d["nombre"]: [x["semilla"] for x in d["candidatos"]] for d in lista(cfg, id)}
        for n, s in cambios.items():
            if n not in cands:
                raise ValueError(f"No existe el dibujo «{n}».")
            if s not in cands[n]:
                raise ValueError(f"El dibujo «{n}» no tiene la semilla {s}.")
        d = {**_elegidos(c), **{n: int(s) for n, s in cambios.items()}}
        _guardar_elegidos(c, d)
        return d


def quitar(cfg: Config, id: str, nombres) -> dict:
    """Saca esos dibujos de elegidos.json (se van a volver a pedir)."""
    c = proyectos.carpeta(cfg, id)
    with _cerrojo:
        d = {n: s for n, s in _elegidos(c).items() if n not in set(nombres)}
        _guardar_elegidos(c, d)
        return d


def fijar_unicos(cfg: Config, id: str) -> None:
    """Un dibujo con un solo candidato vale como elegido: se anota, para que «dibujos» no pida otro candidato."""
    c = proyectos.carpeta(cfg, id)
    with _cerrojo:
        d = _elegidos(c)
        unicos = {x["nombre"]: x["candidatos"][0]["semilla"] for x in lista(cfg, id)
                  if len(x["candidatos"]) == 1 and x["nombre"] not in d}
        if unicos:
            _guardar_elegidos(c, {**d, **unicos})


def al_azar(cfg: Config, id: str) -> dict:
    c = proyectos.carpeta(cfg, id)
    with _cerrojo:
        d = _elegidos(c)
        for x in lista(cfg, id):
            semillas = [y["semilla"] for y in x["candidatos"]]
            if semillas and d.get(x["nombre"]) not in semillas:
                d[x["nombre"]] = random.choice(semillas)
        _guardar_elegidos(c, d)
        return d


def estado_dibujos(cfg: Config, c: Path, g: dict, estilo: str | None) -> str:
    if not estilo:
        return "pendiente"
    cands = candidatos_de(cfg, c, g, estilo)
    if not cands or any(not s for s in cands.values()):
        return "pendiente"
    el = _elegidos(c)
    return "hecho" if all(el.get(n) in s or len(s) == 1 for n, s in cands.items()) else "elegir"


router = APIRouter()


class Cambios(BaseModel):
    cambios: dict[str, int]


@router.get("/api/proyectos/{id}/dibujos")
def ver(request: Request, id: str):
    return lista(request.app.state.cfg, id)


@router.put("/api/proyectos/{id}/elegidos")
def elegir_(request: Request, id: str, datos: Cambios):
    try:
        r = guardar(request.app.state.cfg, id, datos.cambios)
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 422)
    proyectos.marcar_a_mano(request.app.state.cfg, id, dibujos=list(datos.cambios))
    return r


@router.post("/api/proyectos/{id}/elegidos/al-azar")
def azar(request: Request, id: str):
    return al_azar(request.app.state.cfg, id)
