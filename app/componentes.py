"""Componentes: qué equipo tiene la persona, qué motores están instalados y cuáles faltan, e instalarlos.

Instalar es un trabajo más de la cola (`python -m motores.instalar`): va de a uno con los videos y su avance llega
por los mismos eventos.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import ajustes, claude, equipo, estimar
from motor.config import Config, cambiar
from motores import comun, montaje, perfiles
from motores.imagen import instalar as imagen
from motores.voz import instalar as voz

RAIZ = Path(__file__).resolve().parent.parent
ORDEN = ("montaje", "claude", "dibujos", "voz")   # lo que baja rápido, primero
NOMBRES = {"dibujos": "el motor de dibujo", "voz": "el motor de voz", "montaje": "las herramientas del montaje"}
NECESITA = {"dibujos": ("dibujos",), "otros": ("dibujos",), "voz": ("voz", "montaje"), "revisar": ("montaje",),
            "listo": ("montaje",), "todo": ("dibujos", "voz", "montaje"), "auto": ("dibujos", "voz", "montaje"),
            "cambio": ("dibujos", "voz", "montaje"), "sacar_shorts": ("dibujos", "voz", "montaje")}
VOZ_DEL_NIVEL = {"completa": "grande", "media": "pequena", "liviana": "pequena"}


# --- qué hay instalado -------------------------------------------------------------------------------------------

def _carpetas_playwright(cfg: Config):
    propia = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if propia and propia != "0":
        yield Path(propia)
        return
    if montaje.carpeta_navegador(cfg).is_dir():
        yield montaje.carpeta_navegador(cfg)
        return
    if sys.platform == "win32":
        yield Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "ms-playwright"
    elif sys.platform == "darwin":
        yield Path.home() / "Library" / "Caches" / "ms-playwright"
    else:
        yield Path.home() / ".cache" / "ms-playwright"


def faltas(cfg: Config) -> dict[str, list[str]]:
    """Lo que le falta a cada motor para la calidad, la voz y la tarjeta de `cfg`. Vacío es «listo»."""
    dibujos = [] if imagen.entorno_listo(cfg) else ["ComfyUI"]
    dibujos += perfiles.faltan_dibujo(cfg, imagen.carpetas_modelos(cfg))
    if perfiles.usa_gguf(cfg.dibujos_calidad, cfg.tarjeta) and not imagen.hay_nodo_gguf(cfg):
        dibujos.append("ComfyUI-GGUF")
    de_voz = ([] if voz.entorno_listo(cfg) else ["el programa de voz"]) + perfiles.faltan_voz(cfg)
    de_montaje = [] if shutil.which(cfg.ffmpeg) and shutil.which(cfg.ffprobe) else ["ffmpeg"]
    if not any(montaje.hay_chromium(c) for c in _carpetas_playwright(cfg)):
        de_montaje.append("Chromium")
    return {"dibujos": dibujos, "voz": de_voz, "montaje": de_montaje}


def que_falta(cfg: Config, tipo_trabajo: str) -> str | None:
    """El mensaje de lo primero que falta instalar para ese trabajo, o None si se puede hacer."""
    f = faltas(cfg)
    for que in NECESITA.get(tipo_trabajo, ()):
        if f[que]:
            return f"Falta instalar {NOMBRES[que]}. Ve a Componentes."
    return None


# --- estado para la pantalla ---------------------------------------------------------------------------------------

def equipo_de(app) -> equipo.Equipo:
    """El equipo se detecta una vez por servidor; el disco libre se mira siempre."""
    if getattr(app.state, "equipo", None) is None:
        app.state.equipo = equipo.detectar(app.state.cfg.programa)
    return app.state.equipo


def _sin_estrenar(cfg: Config) -> bool:
    """Todavía no hay nada instalado ni la persona eligió la voz o la calidad de los dibujos."""
    return not ajustes.nivel_elegido(cfg) and not imagen.entorno_listo(cfg) and not voz.entorno_listo(cfg)


def para_equipo(cfg: Config, r: dict) -> Config:
    """`cfg` como se va a instalar: para la tarjeta detectada y, la primera vez, con el nivel recomendado."""
    if not r["puede"]:
        return cfg
    nivel = {"dibujos_calidad": r["dibujos"], "voz_modelo": r["voz"]} if _sin_estrenar(cfg) else {}
    return replace(cfg, tarjeta=r["marca"], vram_mb=r["vram_mb"], **nivel)


def _instalacion(cola, que: str):
    """La última instalación de ese motor en esta sesión (en marcha o terminada)."""
    with cola._lock:
        return next((t for t in reversed(cola._todos) if t.tipo == "instalar" and t.opciones.get("que") == que), None)


def _estado_motor(cola, que: str, falta: list[str]) -> dict:
    t = _instalacion(cola, que) if cola is not None else None
    if t is not None and t.estado in ("en_cola", "corriendo"):
        return {"estado": "instalando", "falta": falta, "mensaje": None}
    if not falta:
        return {"estado": "listo", "falta": [], "mensaje": None}
    if t is not None and t.estado == "error":
        return {"estado": "error", "falta": falta, "mensaje": t.mensaje}
    return {"estado": "falta", "falta": falta, "mensaje": None}


def _claude(cola) -> dict:
    e = claude.estado(cola.exe_claude() if cola is not None else claude.exe_claude())
    return {**e, **_estado_motor(cola, "claude", [] if e["instalado"] else ["Claude Code"]), "aviso": e["mensaje"],
            "viejo": e["mensaje"] == claude.VIEJO}


def estado(cfg: Config, cola, eq: equipo.Equipo | None = None) -> dict:
    eq = eq or equipo.detectar(cfg.programa)
    r = equipo.recomendar(eq)
    suya = para_equipo(cfg, r)
    motores = {que: _estado_motor(cola, que, falta) for que, falta in faltas(suya).items()}
    motores["claude"] = _claude(cola)
    instalando = None
    if cola is not None:
        with cola._lock:
            instalando = next((t.dict() for t in cola._todos if t.tipo == "instalar" and t.estado in ("corriendo", "en_cola")), None)
    return {"equipo": eq.dict(), "recomendacion": r, "elegido": {"dibujos": suya.dibujos_calidad, "voz": suya.voz_modelo},
            "niveles": {n: {"bytes": perfiles.bytes_dibujo(n, suya.tarjeta),
                            "tarda_s": estimar.video_medio_s(n, VOZ_DEL_NIVEL[n])} for n in perfiles.NIVELES},
            "voces": {v: {"bytes": sum(m["bytes"] for m in perfiles.modelos_voz(v))} for v in perfiles.VOCES},
            "motores": motores, "instalando": instalando}


# --- instalar ------------------------------------------------------------------------------------------------------

def elegir_carpeta() -> str | None:
    """Abre la ventana de Windows para elegir carpeta (en otro proceso, sin consola). None si se cancela."""
    from app.trabajos import _python_con_consola
    try:
        r = subprocess.run([_python_con_consola(), "-m", "app.dialogo"], cwd=str(RAIZ), stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=600, **comun.sin_ventana())
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace").strip() or None


def _carpeta_models(ruta: str) -> Path:
    """Vale la carpeta «models» o la del ComfyUI que la contiene."""
    p = Path(ruta)
    return next((c for c in (p, p / "models", p / "ComfyUI" / "models") if (c / "diffusion_models").is_dir()), p)


def _carpeta_hf(ruta: str) -> Path:
    p = Path(ruta)
    return p.parent if p.name == "hub" else p


router = APIRouter()


class Instalar(BaseModel):
    que: str
    modelos: str | None = None
    hf: str | None = None


@router.get("/api/componentes")
def ver(request: Request):
    s = request.app.state
    return estado(s.cfg, s.cola, equipo_de(request.app))


@router.post("/api/componentes/buscar-carpeta")
def buscar_carpeta():
    return {"carpeta": elegir_carpeta()}


@router.post("/api/componentes/instalar", status_code=202)
def instalar(request: Request, p: Instalar):
    from app.trabajos import Ocupado
    s = request.app.state
    if p.que != "todo" and p.que not in ORDEN:
        return JSONResponse({"mensaje": "No sé instalar eso."}, 422)
    eq = equipo_de(request.app)
    r = equipo.recomendar(eq)
    if p.que in ("todo", "dibujos", "voz") and eq.detectado and not r["puede"]:
        return JSONResponse({"mensaje": r["motivo"]}, 422)
    cfg = para_equipo(s.cfg, r)
    opciones = {"tarjeta": cfg.tarjeta, "vram": cfg.vram_mb}
    if p.modelos and p.que == "dibujos":
        opciones["modelos"] = str(_carpeta_models(p.modelos))
        faltan = perfiles.faltan_dibujo(cfg, [Path(opciones["modelos"])])
    elif p.hf and p.que == "voz":
        opciones["hf"] = str(_carpeta_hf(p.hf))
        faltan = perfiles.faltan_voz(cfg, Path(opciones["hf"]))
    else:
        faltan = []
    if faltan:
        return JSONResponse({"mensaje": f"En esa carpeta no están: {', '.join(faltan)}."}, 422)
    if p.que in ("todo", "dibujos", "voz") and (cfg.dibujos_calidad, cfg.voz_modelo) != (s.cfg.dibujos_calidad, s.cfg.voz_modelo):
        cambiar(s.cfg, dibujos_calidad=cfg.dibujos_calidad, voz_modelo=cfg.voz_modelo)
    if p.que == "todo":
        f = faltas(cfg)
        f["claude"] = [] if _claude(s.cola)["instalado"] else ["Claude Code"]
        ques = [q for q in ORDEN if f[q]]
    else:
        ques = [p.que]
    hechos = []
    for que in ques:
        try:
            t = s.cola.agregar(None, "instalar", {"que": que, **(opciones if que in ("dibujos", "voz") else {})})
        except Ocupado as e:
            t = _instalacion(s.cola, que)
            if t is None or t.estado not in ("en_cola", "corriendo"):
                return JSONResponse({"mensaje": str(e)}, 409)
        hechos.append(t.dict())
    return hechos
