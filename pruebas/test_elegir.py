"""Elegir dibujos con un clic, pedir otros de uno solo y vistas pequeñas seguras."""
import io
import json

import pytest
from PIL import Image

from app import elegir
from app.proyectos import carpeta, leer
from conftest import cliente_de_prueba, esperar, proyecto_mini


@pytest.fixture
def con_dibujos(cfg_y_cola):          # proyecto mini después de un trabajo «dibujos» del motor falso
    cfg, cola = cfg_y_cola; pid = proyecto_mini(cfg); esperar(cola.agregar(pid, "dibujos"))
    return cfg, pid, cola


def test_lista_dice_donde_se_usa_cada_dibujo(con_dibujos):
    cfg, pid, _ = con_dibujos; l = {d["nombre"]: d for d in elegir.lista(cfg, pid)}
    assert l["casa"]["planos"] == [{"bloque": "largo", "n": 1}] and l["casa__v"]["planos"] == [{"bloque": "short1", "n": 1}]
    assert [c["semilla"] for c in l["casa"]["candidatos"]] == [11, 12] and l["casa"]["elegido"] is None


def test_elegir_y_estado(con_dibujos):
    cfg, pid, _ = con_dibujos
    assert leer(cfg, pid)["estado"]["dibujos"] == "elegir"
    elegir.guardar(cfg, pid, {"casa": 12}); elegir.al_azar(cfg, pid)
    assert json.loads((carpeta(cfg, pid) / "elegidos.json").read_text("utf-8"))["casa"] == 12
    assert leer(cfg, pid)["estado"]["dibujos"] == "hecho"


def test_semilla_que_no_existe(con_dibujos):
    cfg, pid, _ = con_dibujos
    with pytest.raises(ValueError, match="no tiene la semilla 99"):
        elegir.guardar(cfg, pid, {"casa": 99})


def test_semillas_nuevas():
    assert elegir.semillas_nuevas([11, 12]) == (13, 14) and elegir.semillas_nuevas([]) == (11, 12)


def test_pedir_otros(con_dibujos):
    cfg, pid, cola = con_dibujos
    esperar(cola.agregar(pid, "otros", {"nombres": ["casa"], "semillas": (13, 14)}))
    assert [c["semilla"] for c in {d["nombre"]: d for d in elegir.lista(cfg, pid)}["casa"]["candidatos"]] == [11, 12, 13, 14]


def test_pedir_otros_por_la_ruta(con_dibujos, tmp_path):
    cfg, pid, cola = con_dibujos; c = cliente_de_prueba(tmp_path, cola=cola)
    r = c.post(f"/api/proyectos/{pid}/trabajos", json={"tipo": "otros", "nombres": ["casa__v"]})
    assert r.status_code == 202
    esperar(cola.de_proyecto(pid))
    assert [x["semilla"] for x in {d["nombre"]: d for d in elegir.lista(cfg, pid)}["casa__v"]["candidatos"]] == [11, 12, 13, 14]


def test_archivo_seguro_y_vista(tmp_path, con_dibujos):
    cfg, pid, cola = con_dibujos; c = cliente_de_prueba(tmp_path, cola=cola)
    rel = elegir.lista(cfg, pid)[0]["candidatos"][0]["archivo"]
    assert c.get(f"/api/proyectos/{pid}/archivo/../../ajustes.json").status_code == 404
    r = c.get(f"/api/proyectos/{pid}/archivo/{rel}?ancho=480")
    assert r.headers["content-type"] == "image/jpeg" and Image.open(io.BytesIO(r.content)).width == 480
    vista = next((carpeta(cfg, pid) / "trabajo" / "vistas").glob("*.jpg")); antes = vista.stat().st_mtime_ns
    c.get(f"/api/proyectos/{pid}/archivo/{rel}?ancho=480"); assert vista.stat().st_mtime_ns == antes


def test_dos_pedidos_de_la_misma_vista_a_la_vez(tmp_path, monkeypatch):
    """Las dos piden la misma imagen y ancho a la vez; la primera ya se está sirviendo cuando la segunda termina."""
    import os
    import threading
    from app import archivos
    origen = tmp_path / "dibujo.png"; Image.new("RGB", (900, 600), (200, 40, 40)).save(origen)
    reemplazar, barrera, servidas, turno = os.replace, threading.Barrier(2, timeout=5), [], threading.Lock()

    def a_la_vez(a, b):
        if not str(a).endswith(".tmp"):
            return reemplazar(a, b)
        with turno:
            primera = not servidas; servidas.append(None)
        barrera.wait()  # las dos ya guardaron su JPEG
        if primera:
            reemplazar(a, b); servidas[0] = open(b, "rb"); barrera.wait()  # se está sirviendo
        else:
            barrera.wait(); reemplazar(a, b)

    monkeypatch.setattr(archivos.os, "replace", a_la_vez)
    salidas, fallos = [], []
    def pedir():
        try:
            salidas.append(archivos.vista(origen, 480, tmp_path))
        except Exception as e:  # noqa: BLE001
            fallos.append(e)
    hilos = [threading.Thread(target=pedir) for _ in range(2)]; [h.start() for h in hilos]; [h.join(10) for h in hilos]
    for f in servidas:
        f and f.close()
    assert fallos == [] and len(salidas) == 2 and Image.open(salidas[0]).width == 480


def test_elegir_mientras_elige_al_azar_no_pierde_la_eleccion(con_dibujos, monkeypatch):
    """Dos clics seguidos (elegir uno y «elegir el resto al azar») llegan a la vez: la elección hecha no se pierde."""
    import threading
    import time
    cfg, pid, _ = con_dibujos
    leer_antes = elegir._elegidos

    def lento(c):
        d = leer_antes(c)
        if threading.current_thread().name == "azar":
            time.sleep(0.4)
        return d
    monkeypatch.setattr(elegir, "_elegidos", lento); monkeypatch.setattr(elegir.random, "choice", lambda s: s[0])
    h = threading.Thread(target=elegir.al_azar, args=(cfg, pid), name="azar"); h.start(); time.sleep(0.1)
    elegir.guardar(cfg, pid, {"casa": 12}); h.join()
    assert json.loads((carpeta(cfg, pid) / "elegidos.json").read_text("utf-8"))["casa"] == 12
