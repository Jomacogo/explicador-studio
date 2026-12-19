"""Abrir archivos y carpetas con el programa del sistema (reproductor, explorador)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import archivos, proyectos
from app.ajustes import REPOSITORIO
from app.proyectos import NoExiste

# Solo lo que hace el programa: nunca se abre (= ejecuta) un .exe, .bat o similar desde la pantalla.
ABRIBLES = {".mp4", ".png", ".jpg", ".jpeg", ".webp", ".json", ".txt", ".log", ".wav", ".mp3", ".yaml"}


def _lanzar(ruta: Path | str) -> None:
    if sys.platform == "win32":
        os.startfile(str(ruta))  # noqa: S606 (ruta comprobada antes)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(ruta)])
    else:
        subprocess.Popen(["xdg-open", str(ruta)])


def abrir(ruta: Path | str) -> None:
    _lanzar(ruta)


router = APIRouter()


class Abrir(BaseModel):
    que: str
    id: str | None = None
    archivo: str | None = None


@router.post("/api/abrir")
def abrir_ruta(request: Request, datos: Abrir):
    cfg = request.app.state.cfg
    if datos.que == "archivo":
        r = archivos.ruta_segura(cfg, datos.id or "", datos.archivo or "")
        if not r.is_file():
            raise NoExiste("Ese archivo no existe.")
        if r.suffix.lower() not in ABRIBLES:
            return JSONResponse({"mensaje": "Ese tipo de archivo no se abre desde aquí."}, 422)
        abrir(r)
    elif datos.que == "carpeta":
        abrir(proyectos.carpeta(cfg, datos.id or ""))
    elif datos.que == "videos":
        v = proyectos.videos(cfg)
        v.mkdir(parents=True, exist_ok=True)
        abrir(v)
    elif datos.que == "repositorio":   # una dirección fija: con el navegador de siempre, no en la ventana del programa
        abrir(REPOSITORIO)
    else:
        return JSONResponse({"mensaje": f"No sé abrir «{datos.que}»."}, 422)
    return {"ok": True}
