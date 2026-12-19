"""Proyectos de video: carpeta, proyecto.json, estado de cada paso y lista de estilos."""
import json
import time
from datetime import date

import pytest

from app import proyectos
from app.proyectos import NoExiste, carpeta, leer, nuevo
from conftest import cfg_de_prueba, cliente_de_prueba, proyecto_mini
from motor import disco
from motor import guion
from motor.estilo import REPO_ESTILOS, leer_tema
from motor.paquetes import limpio


def test_nuevo_crea_la_carpeta(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = nuevo(cfg, "La caída de Constantinopla: ¡70 barcos!", "fronteras", hoy=date(2026, 12, 16))
    assert pid == "2026-12-16_la-caida-de-constantinopla-70-barcos"
    assert json.loads((carpeta(cfg, pid) / "proyecto.json").read_text("utf-8"))["estilo"] == "fronteras"


def test_nuevo_no_pisa_otro(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    a, b = (nuevo(cfg, "Casa", "fronteras", hoy=date(2026, 12, 16)) for _ in range(2))
    assert b == a + "-2"


def test_nuevo_sin_tema(tmp_path):
    with pytest.raises(ValueError, match="Escribe de qué trata"):
        nuevo(cfg_de_prueba(tmp_path), "   ", "fronteras")


@pytest.mark.parametrize("malo", ["../x", "a/b", "..", "no-existe"])
def test_carpeta_rechaza_rutas_raras(tmp_path, malo):
    with pytest.raises(NoExiste):
        carpeta(cfg_de_prueba(tmp_path), malo)


def test_estado_avanza_con_los_archivos(tmp_path):
    cfg = cfg_de_prueba(tmp_path); pid = proyecto_mini(cfg); c = carpeta(cfg, pid)
    assert leer(cfg, pid)["estado"]["guion"] == "pendiente"
    g, _ = guion.armar(c, leer_tema(REPO_ESTILOS / "fronteras"))
    assert leer(cfg, pid)["estado"]["guion"] == "hecho"
    for w, b in [(c / "trabajo", g), (c / "trabajo" / "short1", g["shorts"][0])]:
        (w / "voz").mkdir(parents=True, exist_ok=True)
        (w / "voz" / "timeline.json").write_text(json.dumps([{"t": e["t"]} for e in b["escenas"]]), "utf-8")
    assert leer(cfg, pid)["estado"]["voz"] == "hecho"


def test_editar_el_yaml_deja_viejo_lo_hecho(tmp_path):
    cfg = cfg_de_prueba(tmp_path); pid = proyecto_mini(cfg); c = carpeta(cfg, pid)
    g, _ = guion.armar(c, leer_tema(REPO_ESTILOS / "fronteras"))
    for n in (limpio(g["titulo"]) + ".mp4", "short1.mp4", "paquete_largo.json"):
        (c / n).write_bytes(b"x")
    assert leer(cfg, pid)["estado"]["listo"] == "hecho"
    time.sleep(0.05); (c / "guion.yaml").write_text((c / "guion.yaml").read_text("utf-8") + "\n", "utf-8")
    assert leer(cfg, pid)["estado"]["listo"] == "pendiente"


def test_api_crear_y_estilos(tmp_path):
    c = cliente_de_prueba(tmp_path)
    r = c.post("/api/proyectos", json={"tema": "Casa", "estilo": "fronteras"})
    assert r.status_code == 201 and r.json()["estado"]["guion"] == "pendiente"
    assert c.post("/api/proyectos", json={"tema": "", "estilo": "fronteras"}).status_code == 422
    nombres = {e["nombre"]: e["titulo"] for e in c.get("/api/estilos").json()}
    assert nombres["codigo"] == "Código" and "titulo:" in c.get("/api/estilos/fronteras/ejemplo").json()["yaml"]
    assert c.get("/api/estilos/fronteras/muestra").headers["content-type"] == "image/jpeg"


def test_leer_mientras_otro_hilo_escribe_no_lo_da_por_vacio(tmp_path):
    """En Windows, leer justo cuando se cambia el nombre del archivo da PermissionError un instante."""
    from app import proyectos
    import threading
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras")
    parar = threading.Event()

    def escribir():
        k = 0
        while not parar.is_set():
            k += 1
            proyectos.guardar(cfg, pid, vuelta=k)
    hilo = threading.Thread(target=escribir)
    hilo.start()
    try:
        f = proyectos.carpeta(cfg, pid) / "proyecto.json"
        vacios = sum(proyectos._json(f) is None for _ in range(4000))
    finally:
        parar.set()
        hilo.join()
    assert vacios == 0


def test_actualizar_no_borra_el_video_si_no_pudo_leerlo(tmp_path, monkeypatch):
    """Con el archivo tomado por otro programa (OneDrive, antivirus) se avisa; no se escribe uno casi vacío encima."""
    from app import proyectos
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras")
    f = proyectos.carpeta(cfg, pid) / "proyecto.json"
    antes = f.read_bytes()
    monkeypatch.setattr(disco, "ESPERA_S", 0.1)
    with monkeypatch.context() as m:
        def ocupado(self, *a, **k):
            raise PermissionError(13, "Permission denied", str(self))
        m.setattr(type(f), "read_text", ocupado)
        with pytest.raises(OSError):
            proyectos.guardar(cfg, pid, tema="otro")
    assert f.read_bytes() == antes


# --- solo un short ------------------------------------------------------------------------------------------------------

def test_nuevo_short_guarda_el_tipo(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "El pueblo que cruza Canadá", "fronteras", tipo="short", duracion="largo", shorts=3)
    p = proyectos.leer(cfg, pid)
    assert p["opciones"] == {"tipo": "short", "shorts": 1} and proyectos.es_short(p)
    assert not proyectos.es_short(proyectos.leer(cfg, proyectos.nuevo(cfg, "Otro", "fronteras", duracion="medio")))


def test_api_crear_un_short(tmp_path):
    c = cliente_de_prueba(tmp_path)
    r = c.post("/api/proyectos", json={"tema": "Una casa", "estilo": "fronteras", "tipo": "short"})
    assert r.status_code == 201 and r.json()["opciones"]["tipo"] == "short"
    r = c.post("/api/proyectos", json={"tema": "Una casa", "estilo": "fronteras", "tipo": "película"})
    assert r.status_code == 422 and r.json()["mensaje"] == "Elige un video largo o solo un short."


def test_estado_listo_de_short_con_solo_short1(tmp_path):
    import shutil

    from conftest import DATOS
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", tipo="short")
    c = proyectos.carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_short" / "guion.yaml", c / "guion.yaml")
    from app import guiones
    assert guiones.analizar(c, guiones._tema(cfg, pid), cfg)["ok"]
    (c / "short1.mp4").write_bytes(b"x")
    assert proyectos.leer(cfg, pid)["estado"]["listo"] == "pendiente"
    (c / "paquete_short1.json").write_text("{}")
    assert proyectos.leer(cfg, pid)["estado"]["listo"] == "hecho"
