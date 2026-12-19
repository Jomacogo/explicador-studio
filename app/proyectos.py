"""Proyectos de video: una carpeta por video en `<datos>/videos`, con `proyecto.json` y su estado.

El estado de cada paso sale de los archivos que hay en la carpeta (nunca de una lista aparte), así que
sobrevive a cerrar el programa y a tocar la carpeta a mano. La marca de tiempo de referencia es la de
`guion.yaml`: lo hecho antes del último cambio al guion queda viejo.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import date, datetime
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

from motor import disco
from motor import estilo as mestilo
from motor.config import Config
from motor.guion import es_short  # noqa: F401 (también la usa el motor)
from motor.paquetes import limpio

PASOS = ("guion", "dibujos", "voz", "revisar", "listo")
TIPOS = ("largo", "short")
DURACIONES = {"muestra": [120, 160], "corto": [450, 550], "medio": None, "largo": [1600, 2000]}  # palabras del largo
MAX_SHORTS = 3
_CANDADO = threading.RLock()  # proyecto.json: leer-cambiar-escribir sin pisar a otro hilo


class NoExiste(KeyError):
    """Proyecto, archivo o plano que no existe (las rutas la vuelven 404)."""

    def __str__(self):
        return str(self.args[0]) if self.args else "No existe."


def videos(cfg: Config) -> Path:
    return cfg.datos / "videos"


def _corto(tema: str) -> str:
    s = unicodedata.normalize("NFKD", tema).encode("ascii", "ignore").decode().lower()
    corto = ""
    for p in re.findall(r"[a-z0-9]+", s):
        siguiente = f"{corto}-{p}" if corto else p
        if len(siguiente) > 40:
            break
        corto = siguiente
    return corto or re.sub(r"[^a-z0-9]", "", s)[:40] or "video"


def lista_estilos(cfg: Config) -> list[dict]:
    sal = []
    for n in mestilo._disponibles(cfg):
        d = mestilo.buscar(n, cfg)
        try:
            t = json.loads((d / "tema.json").read_text("utf-8"))
        except (OSError, ValueError):
            continue
        sal.append({"nombre": n, "titulo": t.get("titulo") or n.capitalize(),
                    "propio": d.parent.resolve() == (cfg.datos / "estilos").resolve()})
    return sal


def _estilo_dir(cfg: Config, nombre: str) -> Path:
    """Solo nombres de la lista (nunca una ruta que llegue de la pantalla)."""
    if nombre not in {e["nombre"] for e in lista_estilos(cfg)}:
        raise NoExiste(f"No encuentro el estilo «{nombre}».")
    return mestilo.buscar(nombre, cfg)


def validar_opciones(duracion: str | None, shorts: int | None) -> None:
    if duracion is not None and duracion not in DURACIONES:
        raise ValueError("Esa duración no existe.")
    if shorts is not None and (isinstance(shorts, bool) or not isinstance(shorts, int) or not 0 <= shorts <= MAX_SHORTS):
        raise ValueError(f"Elige de 0 a {MAX_SHORTS} shorts.")


def palabras_de(cfg: Config, estilo: str, duracion: str) -> list[int]:
    """Rango de palabras del largo para esa duración; «medio» es el del estilo."""
    if DURACIONES.get(duracion):
        return list(DURACIONES[duracion])
    try:
        r = mestilo.leer_tema(_estilo_dir(cfg, estilo)).get("palabras_largo")
    except (NoExiste, OSError, ValueError):
        r = None
    return list(r) if isinstance(r, list) and len(r) == 2 else [950, 1150]


def nuevo(cfg: Config, tema: str, estilo: str, hoy: date | None = None, aleatorio: bool = False,
          duracion: str | None = None, shorts: int | None = None, area: str = "", tipo: str = "largo") -> str:
    """`tipo="short"`: el video es solo un short (sin largo, duración ni miniatura)."""
    tema = (tema or "").strip()
    if not tema and not aleatorio:
        raise ValueError("Escribe de qué trata el video.")
    if tipo not in TIPOS:
        raise ValueError("Elige un video largo o solo un short.")
    validar_opciones(duracion, shorts)
    try:
        _estilo_dir(cfg, estilo)
    except NoExiste as e:
        hay = ", ".join(x["nombre"] for x in lista_estilos(cfg))
        raise ValueError(f"{e} Hay: {hay}") from None
    base = f"{(hoy or date.today()).isoformat()}_{'al-azar' if aleatorio and not tema else _corto(tema)}"
    pid, k = base, 1
    while (videos(cfg) / pid).exists():
        k += 1
        pid = f"{base}-{k}"
    c = videos(cfg) / pid
    c.mkdir(parents=True)
    p = {"version": 1, "tema": tema, "estilo": estilo, "creado": datetime.now().isoformat(timespec="seconds")}
    if aleatorio:
        p["aleatorio"] = True
    if (area or "").strip():
        p["area"] = area.strip()[:200]
    if tipo == "short":
        p["opciones"] = {"tipo": "short", "shorts": 1}
    elif duracion is not None:
        p["opciones"] = {"duracion": duracion, "palabras": palabras_de(cfg, estilo, duracion),
                         "shorts": 2 if shorts is None else shorts}
    escribir_json(c / "proyecto.json", p)
    return pid


def carpeta(cfg: Config, id: str) -> Path:
    if not id or "/" in id or "\\" in id or ".." in id or ":" in id or id.startswith("."):
        raise NoExiste(f"No existe el video «{id}».")
    base = videos(cfg).resolve()
    c = (base / id).resolve()
    if c.parent != base or not c.is_dir():
        raise NoExiste(f"No existe el video «{id}».")
    return c


def escribir_json(f: Path, datos) -> None:
    disco.escribir(f, json.dumps(datos, ensure_ascii=False, indent=1))


def _json(f: Path):
    try:
        return disco.leer_json(f)
    except PermissionError:
        return None


def _proyecto(c: Path) -> dict:
    p = _json(c / "proyecto.json")
    if isinstance(p, dict):
        return p
    g = _json(c / "guion.json")
    tema = g.get("titulo") if isinstance(g, dict) and g.get("titulo") else c.name
    return {"tema": tema, "estilo": None}


def _partes(c: Path, g: dict) -> list[tuple[str, Path, list]]:
    return ([("largo", c / "trabajo", g["escenas"])] if g["escenas"] else []) + [
        (f"short{k}", c / "trabajo" / f"short{k}", s["escenas"]) for k, s in enumerate(g.get("shorts", []), 1)]


def _textos(f: Path):
    tl = _json(f)
    return [e.get("t") for e in tl] if isinstance(tl, list) else None


def _desde(f: Path, t: float) -> bool:
    return f.exists() and f.stat().st_mtime >= t


def estado(cfg: Config, c: Path, p: dict) -> dict[str, str]:
    est = dict.fromkeys(PASOS, "pendiente")
    yml, gj = c / "guion.yaml", c / "guion.json"
    ref = yml if yml.exists() else gj
    g = _json(gj)
    if not ref.exists() or not isinstance(g, dict):
        return est
    T = ref.stat().st_mtime
    try:
        partes = _partes(c, g)
        if _desde(gj, T):
            est["guion"] = "hecho"
            from app import elegir  # aquí para no importarse en círculo
            est["dibujos"] = elegir.estado_dibujos(cfg, c, g, p.get("estilo"))
        if all(_textos(w / "voz" / "timeline.json") == [e["t"] for e in es] for _, w, es in partes):
            est["voz"] = "hecho"
        if all((w / "capturas").is_dir() and any((w / "capturas").glob("*.jpg")) and _desde(w / "capturas", T)
               for _, w, _ in partes):
            est["revisar"] = "hecho"
        listos = [f"{b}.mp4" for b, _, _ in partes if b != "largo"] + (
            [limpio(g["titulo"]) + ".mp4", "paquete_largo.json"] if g["escenas"] else ["paquete_short1.json"])
        if all(_desde(c / n, T) for n in listos):
            est["listo"] = "hecho"
    except (KeyError, TypeError, AttributeError, NoExiste):  # guion.json ajeno, a medio escribir o sin su estilo
        pass
    return est


def leer(cfg: Config, id: str) -> dict:
    c = carpeta(cfg, id)
    p = _proyecto(c)
    return {**p, "id": id, "estado": estado(cfg, c, p)}


def actualizar(cfg: Config, id: str, cambiar: Callable[[dict], None]) -> dict:
    """Lee proyecto.json, lo cambia con `cambiar(p)` y lo escribe, sin que otro hilo pise el cambio."""
    c = carpeta(cfg, id)
    with _CANDADO:
        p = disco.leer_json(c / "proyecto.json")   # si está tomado, sale el error: escribir encima borraría lo que tenía
        p = p if isinstance(p, dict) else {"version": 1, **_proyecto(c)}
        cambiar(p)
        escribir_json(c / "proyecto.json", p)
    return leer(cfg, id)


def guardar(cfg: Config, id: str, **cambios) -> dict:
    return actualizar(cfg, id, lambda p: p.update(cambios))


def a_mano(p: dict) -> dict:
    """Lo que la persona eligió o escribió ella misma: Claude no lo cambia."""
    m = p.get("a_mano") if isinstance(p.get("a_mano"), dict) else {}
    return {"dibujos": list(m.get("dibujos") or []), "planos": list(m.get("planos") or []),
            "miniatura": bool(m.get("miniatura"))}


def marcar_a_mano(cfg: Config, id: str, dibujos=(), planos=(), miniatura: bool = False) -> None:
    def marcar(p: dict) -> None:
        m = a_mano(p)
        m["dibujos"] += [d for d in dibujos if d not in m["dibujos"]]
        for pl in planos:
            m["planos"] = [x for x in m["planos"] if (x["bloque"], x["n"]) != (pl["bloque"], pl["n"])] + [dict(pl)]
        m["miniatura"] = m["miniatura"] or miniatura
        p["a_mano"] = m
    actualizar(cfg, id, marcar)


# --- rutas ---------------------------------------------------------------------------------------

router = APIRouter()


class Nuevo(BaseModel):
    tema: str = ""
    estilo: str = ""
    aleatorio: bool = False
    duracion: str | None = None
    shorts: int | None = None
    area: str = ""
    tipo: str = "largo"


def _trabajo(request: Request, id: str):
    cola = request.app.state.cola
    t = cola.de_proyecto(id) if cola is not None else None
    return t.dict() if t else None


@router.post("/api/proyectos", status_code=201)
def crear(request: Request, datos: Nuevo):
    cfg = request.app.state.cfg
    try:
        pid = nuevo(cfg, datos.tema, datos.estilo, aleatorio=datos.aleatorio, duracion=datos.duracion,
                    shorts=datos.shorts, area=datos.area, tipo=datos.tipo)
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 422)
    return {**leer(cfg, pid), "trabajo": None}


@router.get("/api/proyectos")
def pendientes(request: Request):
    """Los creados aquí (con proyecto.json) que tienen algún paso sin hacer, más nuevos primero."""
    cfg = request.app.state.cfg
    sal = []
    if videos(cfg).is_dir():
        for c in videos(cfg).iterdir():
            if c.is_dir() and isinstance(_json(c / "proyecto.json"), dict):
                p = leer(cfg, c.name)
                if any(v != "hecho" for v in p["estado"].values()):
                    sal.append({**p, "trabajo": _trabajo(request, c.name)})
    return sorted(sal, key=lambda p: (str(p.get("creado", "")), p["id"]), reverse=True)


@router.get("/api/proyectos/{id}")
def uno(request: Request, id: str):
    return {**leer(request.app.state.cfg, id), "trabajo": _trabajo(request, id)}


@router.get("/api/estilos")
def estilos(request: Request):
    return lista_estilos(request.app.state.cfg)


@router.get("/api/estilos/{nombre}/muestra")
def muestra(request: Request, nombre: str):
    f = _estilo_dir(request.app.state.cfg, nombre) / "muestra.jpg"
    if not f.exists():
        raise NoExiste(f"El estilo «{nombre}» no tiene imagen de muestra.")
    return FileResponse(f, media_type="image/jpeg")


@router.get("/api/estilos/{nombre}/ejemplo")
def ejemplo(request: Request, nombre: str, tipo: str = "largo"):
    f = _estilo_dir(request.app.state.cfg, nombre) / "ejemplo" / "guion.yaml"
    if not f.exists():
        raise NoExiste(f"El estilo «{nombre}» no tiene guion de ejemplo.")
    texto = f.read_text("utf-8")
    if tipo == "short":
        from app import guiones  # aquí para no importarse en círculo
        texto = guiones.solo_el_short(texto)
    return {"yaml": texto}
