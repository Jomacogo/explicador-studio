"""Pruebas de pantallas: compilan la interfaz si hace falta y la abren en el Chromium de Playwright."""
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import FALSOS, MOTOR_FALSO, RAIZ, cfg_de_prueba, puerto_libre, servidor_en_hilo

INTERFAZ = RAIZ / "interfaz"
FICHA = "ficha-de-pantallas"


def _fuentes() -> list[Path]:
    return [*(INTERFAZ / "src").rglob("*"), INTERFAZ / "index.html", INTERFAZ / "vite.config.js", INTERFAZ / "package.json"]


@pytest.fixture(scope="session")
def pantallas():
    npm = shutil.which("npm")
    if npm is None:
        pytest.fail("Hace falta Node para compilar las pantallas (npm no está en el PATH).")
    if not (INTERFAZ / "node_modules").is_dir():
        subprocess.run([npm, "ci"], cwd=INTERFAZ, check=True)
    index = INTERFAZ / "dist" / "index.html"
    if not index.exists() or max(f.stat().st_mtime for f in _fuentes() if f.is_file()) > index.stat().st_mtime:
        subprocess.run([npm, "run", "build"], cwd=INTERFAZ, check=True)
    return INTERFAZ / "dist"


@pytest.fixture
def app_viva(pantallas, tmp_path, monkeypatch):
    from app import componentes, servidor, sistema
    from app.equipo import Equipo, Tarjeta
    from app.trabajos import Cola
    cfg = cfg_de_prueba(tmp_path)
    cola = Cola(cfg, motor=MOTOR_FALSO, instalador=[sys.executable, "-u", str(FALSOS / "instalador_falso.py")])
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: Equipo(
        "Windows 11", True, 32768, 200_000, [Tarjeta("nvidia", "NVIDIA GeForce RTX 4060 Ti", 8188, "617.14", 8.9, False)]))
    abiertos = []
    monkeypatch.setattr(sistema, "_lanzar", abiertos.append)
    monkeypatch.setattr(servidor, "motores_instalados", lambda cfg: dict.fromkeys(("imagen", "voz", "ffmpeg", "chromium"), True))
    p = puerto_libre()
    app = servidor.crear_app(cfg, FICHA, p, cola=cola, dist=pantallas)
    srv, hilo = servidor_en_hilo(app, p)
    yield SimpleNamespace(url=f"http://127.0.0.1:{p}/?t={FICHA}", base=f"http://127.0.0.1:{p}", cfg=cfg, cola=cola,
                          abiertos=abiertos, app=app)
    app.state.saliendo = True
    srv.should_exit = True
    cola.apagar()
    hilo.join(10)


@pytest.fixture(scope="module")
def _navegador():
    # Por módulo, no por sesión: sync_playwright deja un bucle asyncio abierto en el hilo principal
    # y las pruebas que vienen después (render, eventos) no podrían usar el suyo.
    from playwright.sync_api import expect, sync_playwright
    expect.set_options(timeout=15_000)   # con varias tandas a la vez, los 5 s de siempre se quedan cortos
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        yield b
        b.close()


@pytest.fixture
def pagina(app_viva, _navegador):
    ctx = _navegador.new_context(permissions=["clipboard-read", "clipboard-write"], viewport={"width": 1360, "height": 880})
    p = ctx.new_page()
    p.goto(app_viva.url)
    yield p
    ctx.close()
