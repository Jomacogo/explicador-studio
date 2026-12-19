"""Ayudas para instalar los motores: entornos con uv y descargas que se retoman, se comprueban y avisan su avance."""
from __future__ import annotations

import hashlib
import http.client
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from motor import disco

UA = "ExplicadorStudio/1.0 (https://github.com/Jomacogo/explicador-studio)"
SIN_VENTANA = 0x08000000  # CREATE_NO_WINDOW: los programas que se abren no sacan ventanas negras
MB = 1_000_000


class SinBajar(RuntimeError):
    """Una descarga que hace otro programa (Playwright, Hugging Face) no terminó, y no se sabe por qué."""


@contextmanager
def en_el_disco_del_programa(programa: Path) -> Iterator[None]:
    """Los temporales y la caché de uv van junto al programa: quien instala en D: lo hace porque C: está lleno, y en el
    mismo disco uv enlaza los archivos en vez de copiarlos. Lo que dejó una instalación cortada se borra al empezar."""
    temporal = Path(programa) / "temporal"
    shutil.rmtree(temporal, ignore_errors=True)
    temporal.mkdir(parents=True, exist_ok=True)
    nuevas = {"TEMP": str(temporal), "TMP": str(temporal), "TMPDIR": str(temporal),
              "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR") or str(Path(programa) / "cache" / "uv")}
    antes, dir_antes = {k: os.environ.get(k) for k in nuevas}, tempfile.tempdir
    os.environ.update(nuevas)
    tempfile.tempdir = None   # que Python vuelva a mirar las variables
    try:
        yield
    finally:
        for k, v in antes.items():
            os.environ.pop(k, None) if v is None else os.environ.update({k: v})
        tempfile.tempdir = dir_antes


@contextmanager
def armar_en(programa: Path) -> Iterator[Path]:
    """Una carpeta vacía dentro de la del programa, para descomprimir: de ahí pasa a su sitio con `poner`."""
    base = Path(programa) / "temporal"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=base, ignore_cleanup_errors=True) as tmp:
        yield Path(tmp)


def poner(carpeta: Path, destino: Path) -> None:
    """`carpeta` pasa a ser `destino` de una vez: un corte nunca deja a medio copiar algo que parece completo."""
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        shutil.rmtree(destino)
    disco.renombrar(carpeta, destino)


def sin_ventana() -> dict:
    """Opciones de subprocess para que nada de lo que se instala abra una consola a la vista."""
    return {"creationflags": SIN_VENTANA} if sys.platform == "win32" else {}


def python_de_venv(venv: Path) -> Path:
    venv = Path(venv)
    return venv / "Scripts" / "python.exe" if sys.platform == "win32" else venv / "bin" / "python"


def exe_uv() -> str | None:
    """uv: EXPLICADOR_UV, el del PATH o el de su instalador (recién puesto, el PATH de antes no lo trae)."""
    if v := os.environ.get("EXPLICADOR_UV"):
        return v
    if v := shutil.which("uv"):
        return v
    propio = Path.home() / ".local" / "bin" / ("uv.exe" if sys.platform == "win32" else "uv")
    return str(propio) if propio.is_file() else None


def uv(*args: str, cwd: Path | None = None) -> None:
    exe = exe_uv()
    if not exe:
        raise RuntimeError("Falta uv (el instalador de Python que usa el aplicativo). Vuelve a correr el comando de "
                           "instalación o instálalo desde https://docs.astral.sh/uv/")
    subprocess.run([exe, *map(str, args)], check=True, cwd=str(cwd) if cwd else None, stdin=subprocess.DEVNULL,
                   **sin_ventana())


def avisar_descarga(hecho: int, total: int, nombre: str, mb: int = MB) -> None:
    """La línea que el aplicativo convierte en la barra de avance (app/progreso.py)."""
    total_mb = max(1, round(total / mb))
    hecho_mb = total_mb if hecho >= total else min(hecho // mb, total_mb)
    print(f"descarga {hecho_mb}/{total_mb} MB {nombre}", flush=True)


def _sumar(ruta: Path, h) -> None:
    with open(ruta, "rb") as f:
        while b := f.read(4 * 1024 * 1024):
            h.update(b)


ESPERAS = (2, 5, 15, 30)   # segundos antes de cada intento mientras no llegue nada nuevo


def _es_la_conexion(e: OSError | http.client.HTTPException) -> bool:
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (408, 429, 500, 502, 503, 504)
    return isinstance(e, (TimeoutError, ConnectionError, urllib.error.URLError, ssl.SSLError, http.client.HTTPException))


def bajar(url: str, destino: Path, sha256: str | None = None, bytes_: int | None = None, nombre: str | None = None) -> Path:
    """Baja `url` a `destino`. Si se corta, sigue sola desde donde quedó (si el servidor lo permite); si no llega nada en
    varios intentos se rinde, y la próxima vez sigue desde ahí.

    `destino` solo aparece cuando llegó entero y, si se da `sha256`, cuando la suma es la correcta."""
    destino = Path(destino)
    nombre = nombre or destino.name
    if destino.exists():
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + ".parcial")
    seguidos = 0
    while True:
        antes = parcial.stat().st_size if parcial.exists() else 0
        try:
            return _bajar(url, destino, parcial, sha256, bytes_, nombre)
        except (OSError, http.client.HTTPException) as e:
            if parcial.exists() and parcial.stat().st_size > antes:
                seguidos = 0
            if not _es_la_conexion(e) or seguidos >= len(ESPERAS):
                if isinstance(e, OSError):
                    raise
                raise ConnectionError(f"Se cortó la descarga de {nombre}") from e
            print(f"Se cortó la descarga de {nombre}. Sigo desde donde quedó en {ESPERAS[seguidos]} s… ({type(e).__name__}: {e})", flush=True)
            time.sleep(ESPERAS[seguidos])
            seguidos += 1


def _bajar(url: str, destino: Path, parcial: Path, sha256: str | None, bytes_: int | None, nombre: str) -> Path:
    hecho = parcial.stat().st_size if parcial.exists() else 0
    h = hashlib.sha256()
    cab = {"User-Agent": UA}
    if hecho:
        cab["Range"] = f"bytes={hecho}-"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=cab), timeout=60) as r:
            if hecho and r.status == 206:
                _sumar(parcial, h)
            else:
                hecho = 0
            largo = int(r.headers.get("Content-Length") or 0)
            total = hecho + largo if largo else (bytes_ or 0)
            aviso = 0.0
            with open(parcial, "ab" if hecho else "wb") as f:
                while b := r.read(1024 * 1024):
                    f.write(b)
                    h.update(b)
                    hecho += len(b)
                    if total and time.monotonic() - aviso >= 1:
                        aviso = time.monotonic()
                        avisar_descarga(hecho, total, nombre)
    except urllib.error.HTTPError as e:
        if e.code != 416 or not hecho:
            raise
        _sumar(parcial, h)   # ya estaba entero: faltaba comprobarlo
        total = hecho
    if total and hecho < total:
        raise ConnectionError(f"Se cortó la descarga de {nombre}")   # queda el .parcial para seguir después
    if total:
        avisar_descarga(hecho, total, nombre)
    if sha256 and h.hexdigest() != sha256:
        parcial.unlink()
        raise RuntimeError(f"La descarga de {nombre} llegó dañada; vuelve a darle a Instalar.")
    parcial.replace(destino)
    return destino


MARCA = "explicador-listo.txt"


def huella(*partes: str) -> str:
    """Huella de lo que se instala en un entorno: si cambian los requisitos, se vuelve a instalar."""
    return hashlib.sha1("\n".join(partes).encode()).hexdigest()[:16]


def entorno_listo(venv: Path, h: str) -> bool:
    """El entorno quedó completo (la marca se escribe solo cuando terminaron todas las instalaciones)."""
    m = Path(venv) / MARCA
    return python_de_venv(venv).exists() and m.exists() and m.read_text(encoding="utf-8").strip() == h


def marcar_listo(venv: Path, h: str) -> None:
    (Path(venv) / MARCA).write_text(h, encoding="utf-8")
