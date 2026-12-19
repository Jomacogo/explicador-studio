"""Archivos de un proyecto para la pantalla: rutas seguras y vistas pequeñas (JPEG en caché)."""
from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path, PurePosixPath

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse
from PIL import Image

from app import proyectos
from app.proyectos import NoExiste
from motor.config import Config

IMAGENES = {".png", ".jpg", ".jpeg", ".webp"}


def ruta_segura(cfg: Config, id: str, rel: str) -> Path:
    """La ruta `rel` dentro de la carpeta del proyecto; cualquier cosa que se salga → NoExiste."""
    c = proyectos.carpeta(cfg, id)
    partes = PurePosixPath(rel.replace("\\", "/")).parts if rel else ()
    if not partes or rel.startswith(("/", "\\")) or ":" in rel or any(p in ("..", ".") for p in partes):
        raise NoExiste("Ese archivo no existe.")
    r = c.joinpath(*partes).resolve()
    if r == c or c not in r.parents:
        raise NoExiste("Ese archivo no existe.")
    return r


def vista(ruta: Path, ancho: int, carpeta: Path | None = None) -> Path:
    """JPEG de `ancho` píxeles en `<carpeta>/trabajo/vistas/`, hecho una sola vez por archivo y fecha."""
    carpeta = carpeta or ruta.parent
    st = ruta.stat()
    clave = hashlib.sha1(f"{ruta}|{st.st_mtime_ns}|{st.st_size}|{ancho}".encode()).hexdigest()
    dst = carpeta / "trabajo" / "vistas" / f"{clave}.jpg"
    if dst.exists():
        return dst
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(ruta) as im:
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            fondo = Image.new("RGB", im.size, (255, 255, 255))
            fondo.paste(im, mask=im.split()[-1])
            im = fondo
        else:
            im = im.convert("RGB")
        if im.width > ancho:
            im = im.resize((ancho, max(1, round(im.height * ancho / im.width))), Image.LANCZOS)
        tmp = dst.with_name(f"{dst.stem}.{uuid.uuid4().hex}.tmp")  # uno por pedido: dos a la vez no se pisan
        im.save(tmp, "JPEG", quality=85)
    try:
        os.replace(tmp, dst)
    except OSError:  # en Windows falla si otro pedido ya la puso y la está sirviendo: sirve esa
        tmp.unlink(missing_ok=True)
        if not dst.exists():
            raise
    return dst


router = APIRouter()


@router.get("/api/proyectos/{id}/archivo/{rel:path}")
def archivo(request: Request, id: str, rel: str, ancho: int | None = None):
    cfg = request.app.state.cfg
    r = ruta_segura(cfg, id, rel)
    if not r.is_file():
        raise NoExiste("Ese archivo no existe.")
    if ancho and r.suffix.lower() in IMAGENES:
        r = vista(r, max(16, min(ancho, 4096)), proyectos.carpeta(cfg, id))
    return FileResponse(r, headers={"Cache-Control": "no-cache"})
