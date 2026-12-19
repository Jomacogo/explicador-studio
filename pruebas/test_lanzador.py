"""Lanzador: ventana propia, una sola copia abierta, registro en archivo y Salir."""
import json
import logging
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import httpx2 as httpx
import pytest

from app import lanzador
from app.lanzador import buscar_navegador, configurar_registro, instancia, orden_ventana
from app.servidor import crear_app
from app.trabajos import Cola
from conftest import MOTOR_FALSO, RAIZ, cfg_de_prueba, cliente_de_prueba, proyecto_mini, puerto_libre, servidor_en_hilo


def espera_json(ruta, seg: float = 20) -> dict:
    limite = time.time() + seg
    while True:
        try:
            return json.loads(ruta.read_text("utf-8"))
        except (OSError, ValueError):
            assert time.time() < limite, f"no apareció {ruta}"
            time.sleep(0.1)


def _leer_eventos(base: str, galleta: dict) -> None:
    try:
        with httpx.stream("GET", base + "/api/eventos", cookies=galleta, timeout=None) as r:
            for _ in r.iter_lines():
                pass
    except httpx.HTTPError:
        pass


def test_navegador_en_windows_prefiere_chrome_y_luego_edge():
    env = {"ProgramFiles": r"C:\PF", "ProgramFiles(x86)": r"C:\PF86", "LOCALAPPDATA": r"C:\LAD"}
    edge = r"C:\PF86\Microsoft\Edge\Application\msedge.exe"
    assert buscar_navegador("win32", existe=lambda p: p == edge, which=lambda n: None, env=env) == edge
    assert buscar_navegador("win32", existe=lambda p: False, which=lambda n: None, env=env) is None


def test_orden_ventana(tmp_path):
    o = orden_ventana("chrome", "http://127.0.0.1:5/?t=x", tmp_path)
    assert o[1] == "--app=http://127.0.0.1:5/?t=x" and o[2] == f"--user-data-dir={tmp_path}"


def test_instancia_viva_y_vieja(tmp_path):
    cfg = cfg_de_prueba(tmp_path); p = puerto_libre(); cfg.datos.mkdir(parents=True)
    srv, hilo = servidor_en_hilo(crear_app(cfg, "f", p), p)
    (cfg.datos / "app.json").write_text(json.dumps({"puerto": p, "ficha": "f", "pid": 1}), "utf-8")
    assert instancia(cfg)["puerto"] == p
    srv.should_exit = True; hilo.join(5)
    assert instancia(cfg) is None and (cfg.datos / "app.json").exists()  # solo lo reescribe quien tiene el candado


def test_segunda_copia_abre_ventana_de_la_primera(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); p = puerto_libre(); abiertas = []; cfg.datos.mkdir(parents=True)
    srv, hilo = servidor_en_hilo(crear_app(cfg, "f", p), p)
    (cfg.datos / "app.json").write_text(json.dumps({"puerto": p, "ficha": "f", "pid": 1}), "utf-8")
    monkeypatch.setenv("EXPLICADOR_DATOS", str(cfg.datos)); monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(cfg.programa))
    monkeypatch.setattr(lanzador, "abrir_ventana", lambda cfg, url: abiertas.append(url))
    monkeypatch.setattr(lanzador.uvicorn.Server, "run", lambda self: pytest.fail("arrancó un segundo servidor"))
    assert lanzador.main([]) == 0 and abiertas == [f"http://127.0.0.1:{p}/?t=f"]
    srv.should_exit = True; hilo.join(5)


def test_segunda_copia_durante_el_arranque_espera_a_la_primera(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); p = puerto_libre(); abiertas = []; resultado = []; cfg.datos.mkdir(parents=True)
    primera = lanzador._Candado(cfg.datos / "app.lock"); assert primera.tomar()  # la primera copia está arrancando
    (cfg.datos / "app.json").write_text(json.dumps({"puerto": p, "ficha": "f", "pid": 1}), "utf-8")  # aún sin servidor
    monkeypatch.setenv("EXPLICADOR_DATOS", str(cfg.datos)); monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(cfg.programa))
    monkeypatch.setattr(lanzador, "abrir_ventana", lambda cfg, url: abiertas.append(url))
    run = lanzador.uvicorn.Server.run
    monkeypatch.setattr(lanzador.uvicorn.Server, "run",
                        lambda self: run(self) if self.config.port == p else resultado.append("segundo servidor"))
    hilo = threading.Thread(target=lambda: resultado.append(lanzador.main([])), daemon=True); hilo.start()
    try:
        time.sleep(3)  # en Windows, conectar a un puerto cerrado tarda unos 2 s
        assert (cfg.datos / "app.json").exists(), "la segunda copia borró el app.json de la primera"
        srv, h = servidor_en_hilo(crear_app(cfg, "f", p), p)  # la primera termina de arrancar
        hilo.join(10)
        assert resultado == [0] and abiertas == [f"http://127.0.0.1:{p}/?t=f"]
        srv.should_exit = True; h.join(5)
    finally:
        primera.f.close()


def test_copia_que_espera_arranca_si_la_otra_se_cierra(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); arranco = []; resultado = []; cfg.datos.mkdir(parents=True)
    otra = lanzador._Candado(cfg.datos / "app.lock"); assert otra.tomar()  # otra copia cerrándose tras «Salir»
    monkeypatch.setenv("EXPLICADOR_DATOS", str(cfg.datos)); monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(cfg.programa))
    monkeypatch.setattr(lanzador.uvicorn.Server, "run", lambda self: arranco.append(True))
    hilo = threading.Thread(target=lambda: resultado.append(lanzador.main(["--sin-ventana"])), daemon=True); hilo.start()
    time.sleep(0.5); otra.f.close()  # la otra termina de cerrarse
    hilo.join(8)
    assert arranco == [True] and resultado == [0]


def test_salir_avisa_si_hay_trabajo(tmp_path, monkeypatch):
    monkeypatch.setenv("MOTOR_FALSO_PAUSA", "0.5")
    cola = Cola(cfg_de_prueba(tmp_path), motor=MOTOR_FALSO); c = cliente_de_prueba(tmp_path, cola=cola)
    c.app.state.servidor = SimpleNamespace(should_exit=False)
    cola.agregar(proyecto_mini(cola.cfg), "voz")
    r = c.post("/api/salir", json={}); assert r.status_code == 409 and "trabajo en marcha" in r.json()["mensaje"]
    assert c.post("/api/salir", json={"forzar": True}).status_code == 200 and c.app.state.servidor.should_exit


def test_registro_con_pythonw(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); monkeypatch.setattr(sys, "stdout", None); monkeypatch.setattr(sys, "stderr", None)
    configurar_registro(cfg); logging.getLogger("app").info("hola registro")
    assert "hola registro" in (cfg.datos / "registro" / "app.log").read_text("utf-8")


@pytest.mark.lento
def test_arranca_y_sale_aunque_haya_eventos_abiertos(tmp_path):
    env = {**os.environ, "EXPLICADOR_DATOS": str(tmp_path / "d"), "EXPLICADOR_PROGRAMA": str(tmp_path / "p")}
    proc = subprocess.Popen([sys.executable, "-m", "app", "--sin-ventana"], cwd=RAIZ, env=env)
    try:
        a = espera_json(tmp_path / "d" / "app.json")
        galleta = {f"ficha_{a['puerto']}": a["ficha"]}; base = f"http://127.0.0.1:{a['puerto']}"
        hilo = threading.Thread(target=lambda: _leer_eventos(base, galleta), daemon=True); hilo.start(); time.sleep(0.5)
        assert httpx.post(base + "/api/salir", json={}, cookies=galleta).status_code == 200
        assert proc.wait(timeout=10) == 0 and not (tmp_path / "d" / "app.json").exists()
    finally:
        if proc.poll() is None:
            proc.kill()
