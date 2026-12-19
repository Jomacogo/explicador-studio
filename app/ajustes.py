"""Ajustes del programa en `<datos>/ajustes.json`: de qué trata el canal y lo que se propone para cada video nuevo."""
from __future__ import annotations

import threading

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import VERSION
from motor import config
from motor.config import Config
from motores import perfiles

POR_DEFECTO = {"area_canal": "", "duracion": "medio", "shorts": 2}
MAX_AREA = 200
NIVEL = ("voz_modelo", "dibujos_calidad")
CREDITOS = "Hecho por José M. Correa (Jomacogo)"
REPOSITORIO = "https://github.com/Jomacogo/explicador-studio"
OCUPADO = "Espera a que termine el trabajo en marcha para cambiar la voz o los dibujos."


DANADO = (f"No pude leer tus ajustes y empecé con los de fábrica. Los de antes quedaron en «{config.DANADO}», en la carpeta de "
          "Explicador Studio. Revisa la voz y los dibujos aquí, y en Componentes las carpetas que hayas enlazado.")


def _todo(cfg: Config) -> dict:
    """El archivo entero: también guarda lo de los motores (motor/config.py), que aquí no se toca."""
    return config.leer_ajustes(cfg.datos)


def nivel_elegido(cfg: Config) -> bool:
    """¿La persona ya eligió la voz o la calidad de los dibujos? Si no, vale lo recomendado para su tarjeta."""
    return bool(_todo(cfg).get("nivel_elegido"))


def leer(cfg: Config) -> dict:
    d = _todo(cfg)
    return {k: d.get(k, v) for k, v in POR_DEFECTO.items()}


def guardar(cfg: Config, **cambios) -> dict:
    from app.proyectos import validar_opciones
    a = {}

    def aplicar(d: dict) -> None:   # con el archivo ya tomado: un cambio que llegó justo antes no se pierde
        a.update({k: cambios[k] if cambios.get(k) is not None else d.get(k, v) for k, v in POR_DEFECTO.items()})
        a["area_canal"] = str(a["area_canal"]).strip()[:MAX_AREA]
        validar_opciones(a["duracion"], a["shorts"])
        d.update(a)
    config.cambiar_ajustes(cfg.datos, aplicar)
    return a


def completo(app) -> dict:
    """Todo lo que muestra la pantalla de Ajustes."""
    from app import componentes, equipo
    from app.proyectos import videos
    cfg = app.state.cfg
    eq = componentes.equipo_de(app)
    r = equipo.recomendar(eq)
    suya = componentes.para_equipo(cfg, r)
    return {**leer(cfg), "voz_modelo": suya.voz_modelo, "dibujos_calidad": suya.dibujos_calidad, "fotos_archivo": cfg.fotos_archivo,
            "carpeta_videos": str(videos(cfg)), "version": VERSION, "creditos": CREDITOS, "repositorio": REPOSITORIO,
            "recomendado": {"dibujos": r["dibujos"], "voz": r["voz"]} if r["puede"] else None,
            "avisos": ([DANADO] if cfg.datos in config.apartados else []) + equipo.alcanza(eq, suya.dibujos_calidad, suya.voz_modelo)}


router = APIRouter()
_uno_a_la_vez = threading.Lock()   # dos cambios casi juntos (la voz y los dibujos) no se pisan


@router.get("/api/ajustes")
def ver(request: Request):
    return completo(request.app)


@router.put("/api/ajustes")
def cambiar(request: Request, datos: dict):
    """Cualquier parte de los ajustes; si algo no vale, no se guarda nada."""
    with _uno_a_la_vez:
        return _cambiar(request, datos)


def _cambiar(request: Request, datos: dict):
    s = request.app.state
    motor = {k: datos[k] for k in ("voz_modelo", "dibujos_calidad", "fotos_archivo") if datos.get(k) is not None}
    if motor.get("voz_modelo", "grande") not in perfiles.VOCES:
        return JSONResponse({"mensaje": "Esa voz no existe."}, 422)
    if motor.get("dibujos_calidad", "completa") not in perfiles.NIVELES:
        return JSONResponse({"mensaje": "Esa calidad de dibujos no existe."}, 422)
    if not isinstance(motor.get("fotos_archivo", True), bool):
        return JSONResponse({"mensaje": "Las fotos de archivo solo se encienden o se apagan."}, 422)
    nivel = {k: v for k, v in motor.items() if k in NIVEL}
    if s.cola is not None and s.cola.ocupada() and any(getattr(s.cfg, k) != v for k, v in nivel.items()):
        return JSONResponse({"mensaje": OCUPADO}, 409)
    if nivel:   # el otro se queda como se le estaba mostrando, no como venía de fábrica
        antes = completo(request.app)
        motor.update({k: antes[k] for k in NIVEL if k not in nivel})
    try:
        guardar(s.cfg, **{k: datos.get(k) for k in POR_DEFECTO})
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 422)
    if motor:
        config.cambiar(s.cfg, **motor)
    if nivel:
        config.cambiar_ajustes(s.cfg.datos, lambda d: d.update(nivel_elegido=True))
    return completo(request.app)
