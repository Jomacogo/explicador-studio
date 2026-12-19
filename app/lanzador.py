"""Lanzador: `python -m app [--sin-ventana]`.

Elige un puerto libre, crea la ficha de sesión, la deja en `<datos>/app.json` y abre una ventana de
Chrome o Edge en modo aplicación (con su propio perfil). Si ya hay una copia abierta, abre otra
ventana de esa copia y sale: nunca hay dos servidores (ni dos colas usando la tarjeta a la vez).
"""
from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

from app.servidor import crear_app
from motor import config
from motor.config import Config

log = logging.getLogger("explicador.lanzador")


def buscar_navegador(plataforma: str = sys.platform, existe=os.path.exists, which=shutil.which, env=os.environ) -> str | None:
    if plataforma == "win32":
        chrome = r"Google\Chrome\Application\chrome.exe"
        edge = r"Microsoft\Edge\Application\msedge.exe"
        candidatos = [f"{env[v]}\\{chrome}" for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA") if env.get(v)]
        candidatos += [f"{env[v]}\\{edge}" for v in ("ProgramFiles(x86)", "ProgramFiles") if env.get(v)]
        return next((c for c in candidatos if existe(c)), None)
    if plataforma == "darwin":
        candidatos = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                      "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
        return next((c for c in candidatos if existe(c)), None)
    return next((r for n in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge") if (r := which(n))), None)


def orden_ventana(nav: str, url: str, perfil: Path) -> list[str]:
    return [nav, f"--app={url}", f"--user-data-dir={perfil}", "--no-first-run", "--no-default-browser-check",
            "--window-size=1360,880"]


def abrir_ventana(cfg: Config, url: str) -> None:
    nav = buscar_navegador()
    if nav is None:
        log.info("sin Chrome ni Edge: se abre el navegador por defecto")
        webbrowser.open(url)
        return
    perfil = cfg.programa / "ventana"
    perfil.mkdir(parents=True, exist_ok=True)
    subprocess.Popen(orden_ventana(nav, url, perfil), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True)


def _sin_proxy() -> urllib.request.OpenerDirector:
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))  # 127.0.0.1 nunca por un proxy


def instancia(cfg: Config) -> dict | None:
    """La copia abierta según `<datos>/app.json`, si contesta. No borra nada: puede ser una copia que aún
    arranca; el archivo viejo lo reescribe la copia que consigue el candado."""
    try:
        a = json.loads((cfg.datos / "app.json").read_text("utf-8"))
        r = _sin_proxy().open(f"http://127.0.0.1:{int(a['puerto'])}/api/hola", timeout=2)
        if json.loads(r.read()).get("app") == "explicador-studio":
            return a
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def configurar_registro(cfg: Config) -> None:
    """Registro en `<datos>/registro/app.log` (1 MB × 3). Funciona arrancado con pythonw (sin consola)."""
    for nombre in ("stdout", "stderr"):
        if getattr(sys, nombre) is None:
            setattr(sys, nombre, open(os.devnull, "w", encoding="utf-8"))
    carpeta = cfg.datos / "registro"
    carpeta.mkdir(parents=True, exist_ok=True)
    raiz = logging.getLogger()
    for h in [h for h in raiz.handlers if getattr(h, "_explicador", False)]:
        raiz.removeHandler(h)
        h.close()
    h = logging.handlers.RotatingFileHandler(carpeta / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    h._explicador = True
    raiz.addHandler(h)
    raiz.setLevel(logging.INFO)


def _puerto_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class _Candado:
    """Candado del sistema sobre `<datos>/app.lock`: lo tiene la copia que corre y se suelta solo si muere."""

    def __init__(self, ruta: Path):
        self.f = open(ruta, "a+")

    def tomar(self) -> bool:
        try:
            if sys.platform == "win32":
                import msvcrt
                self.f.seek(0)
                msvcrt.locking(self.f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False


def _esperar(cfg: Config, candado: _Candado, seg: float = 15) -> dict | bool | None:
    """Otra copia arranca o se está cerrando: su app.json en cuanto conteste, o True si soltó el candado."""
    limite = time.time() + seg
    while time.time() < limite:
        if a := instancia(cfg):
            return a
        if candado.tomar():
            return True
        time.sleep(0.2)
    return None


def _abrir_al_arrancar(servidor: uvicorn.Server, cfg: Config, url: str) -> None:
    limite = time.time() + 60
    while not servidor.started and time.time() < limite and not servidor.should_exit:
        time.sleep(0.05)
    if servidor.started:
        abrir_ventana(cfg, url)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app", description="Abre Explicador Studio.")
    ap.add_argument("--sin-ventana", action="store_true", help="solo el servidor (para pruebas)")
    a = ap.parse_args(argv)
    cfg = config.cargar()
    cfg.datos.mkdir(parents=True, exist_ok=True)
    configurar_registro(cfg)
    if cfg.datos in config.apartados:
        log.warning("ajustes.json no se podía leer: quedó como %s y se abre con los de fábrica", config.DANADO)

    def a_la_copia_abierta(previa: dict) -> int:
        log.info("ya hay una copia abierta en el puerto %s: se abre otra ventana", previa["puerto"])
        if not a.sin_ventana:
            abrir_ventana(cfg, f"http://127.0.0.1:{previa['puerto']}/?t={previa['ficha']}")
        return 0

    if previa := instancia(cfg):
        return a_la_copia_abierta(previa)
    candado = _Candado(cfg.datos / "app.lock")
    if not candado.tomar():  # otra copia está arrancando o cerrándose ahora mismo
        r = _esperar(cfg, candado)
        if isinstance(r, dict):
            return a_la_copia_abierta(r)
        if r is None:
            log.warning("otra copia tiene el candado y no contesta")
            return 1

    puerto, ficha = _puerto_libre(), secrets.token_urlsafe(24)
    app_json = cfg.datos / "app.json"
    app_json.write_text(json.dumps({"puerto": puerto, "ficha": ficha, "pid": os.getpid()}), "utf-8")
    app = crear_app(cfg, ficha, puerto)
    servidor = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_config=None,
                                             timeout_graceful_shutdown=3))
    app.state.servidor = servidor
    log.info("Explicador Studio en http://127.0.0.1:%s (datos: %s)", puerto, cfg.datos)
    if not a.sin_ventana:
        threading.Thread(target=_abrir_al_arrancar, args=(servidor, cfg, f"http://127.0.0.1:{puerto}/?t={ficha}"),
                         daemon=True).start()
    try:
        servidor.run()
    finally:
        app.state.cola.apagar()
        app.state.inicio_claude.cancelar()
        try:
            if json.loads(app_json.read_text("utf-8")).get("ficha") == ficha:
                app_json.unlink()
        except (OSError, ValueError):
            pass
        log.info("cerrado")
    return 0
