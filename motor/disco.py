"""Leer, escribir y mover archivos sin dejarlos nunca a medias, aunque se vaya la luz o haya otro programa en lo mismo."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

ESPERA_S = 2.0    # cuánto se espera a que otro programa suelte un archivo
CANDADO_S = 10.0
_HILO = threading.RLock()
_TOMADOS: set[str] = set()


def _cambiar_de_nombre(de: Path, a: Path, plazo_s: float) -> None:
    """os.replace; en Windows reintenta mientras alguien (OneDrive, un antivirus, otra lectura) lo tenga tomado."""
    hasta = time.monotonic() + plazo_s
    while True:
        try:
            os.replace(de, a)
            return
        except PermissionError:
            if time.monotonic() >= hasta:
                raise
            time.sleep(0.05)


def escribir(f: Path, datos: str | bytes) -> None:
    """A un temporal, al disco y luego se cambia de nombre de una vez: si se va la luz queda el de antes."""
    f = Path(f)
    tmp = f.with_name(f".{f.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        with open(tmp, "wb") as h:
            h.write(datos.encode("utf-8") if isinstance(datos, str) else datos)
            h.flush()
            os.fsync(h.fileno())
        _cambiar_de_nombre(tmp, f, ESPERA_S)
    finally:
        tmp.unlink(missing_ok=True)


def leer_json(f: Path):
    """El contenido, o None si no está o no es JSON. Windows da PermissionError un instante mientras otro cambia el
    archivo: se reintenta, y si sigue tomado sale ese error."""
    hasta = time.monotonic() + ESPERA_S
    while True:
        try:
            return json.loads(Path(f).read_text("utf-8"))
        except PermissionError:
            if time.monotonic() >= hasta or Path(f).is_dir():
                raise
            time.sleep(0.01)
        except (OSError, ValueError):
            return None


def renombrar(de: Path, a: Path, plazo_s: float = 15.0) -> None:
    """Una carpeta ya completa pasa a su sitio de una vez. Las dos tienen que estar en el mismo disco."""
    _cambiar_de_nombre(Path(de), Path(a), plazo_s)


def _candado_del_sistema(h, tomar: bool) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt
            h.seek(0)
            msvcrt.locking(h.fileno(), msvcrt.LK_NBLCK if tomar else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(h.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB if tomar else fcntl.LOCK_UN)
        return True
    except OSError:
        return False


@contextmanager
def candado(ruta: Path):
    """Uno a la vez, entre hilos y entre programas. El mismo hilo lo puede volver a tomar, y se suelta solo si el programa
    muere. Si en `CANDADO_S` no se consigue (un disco de red que no sabe de candados), se sigue igual."""
    ruta = Path(ruta)
    clave = str(ruta.absolute())
    with _HILO:
        if clave in _TOMADOS:
            yield
            return
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with open(ruta, "a+b") as h:
            hasta = time.monotonic() + CANDADO_S
            while not (mio := _candado_del_sistema(h, True)) and time.monotonic() < hasta:
                time.sleep(0.02)
            _TOMADOS.add(clave)
            try:
                yield
            finally:
                _TOMADOS.discard(clave)
                if mio:
                    _candado_del_sistema(h, False)
