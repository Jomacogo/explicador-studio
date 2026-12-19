"""Biblioteca: tarjetas que aguantan carpetas tocadas a mano, duraciones en caché, saltos en el video y abrir."""
import json
import time

from app import biblioteca, sistema
from app.proyectos import videos
from app.trabajos import Cola
from conftest import MOTOR_FALSO, cfg_de_prueba, cliente_de_prueba, proyecto_mini


def espera_progreso(t, seg: float = 15) -> None:
    limite = time.time() + seg
    while t.progreso is None:
        assert time.time() < limite and t.estado in ("en_cola", "corriendo"), "el trabajo no avanzó"
        time.sleep(0.05)


def _carpeta(cfg, nombre, archivos):
    c = videos(cfg) / nombre; c.mkdir(parents=True)
    for n, contenido in archivos.items():
        (c / n).write_text(contenido, "utf-8") if isinstance(contenido, str) else (c / n).write_bytes(contenido)
    return c


def test_lista_aguanta_carpetas_tocadas_a_mano(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); monkeypatch.setattr(biblioteca, "_ffprobe", lambda cfg, r: 61.0)
    _carpeta(cfg, "vacia", {})
    _carpeta(cfg, "solo_shorts", {"guion.json": json.dumps({"titulo": "Cortés", "escenas": [], "shorts": [{}, {}]}),
                                  "short1.mp4": b"x", "short2.mp4": b"x", "miniatura.png": b"x"})
    _carpeta(cfg, "roto", {"guion.json": "{no es json", "Mi video.mp4": b"x"})
    _carpeta(cfg, "borrado", {"proyecto.json": json.dumps({"version": 1, "tema": "Tulipanes", "estilo": "codigo", "creado": "2026-12-15T10:00:00"})})
    cola = Cola(cfg, motor=MOTOR_FALSO)
    t = {x["id"]: x for x in biblioteca.lista(cfg, cola)}
    cola.apagar()
    assert "vacia" not in t
    assert t["solo_shorts"]["titulo"] == "Cortés" and t["solo_shorts"]["tipo"] == "short" and t["solo_shorts"]["shorts"] == 2
    assert t["roto"]["titulo"] == "Mi video" and t["roto"]["tipo"] == "largo" and t["roto"]["duracion"] == 61.0
    assert t["borrado"]["tipo"] is None and t["borrado"]["estilo"] == "codigo"


def test_titulo_que_no_es_texto_no_tumba_la_biblioteca(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); monkeypatch.setattr(biblioteca, "_ffprobe", lambda cfg, r: 61.0)
    _carpeta(cfg, "a_mano", {"guion.json": json.dumps({"titulo": 1453}), "La caida.mp4": b"x"})
    _carpeta(cfg, "bien", {"guion.json": json.dumps({"titulo": "Cortés"}), "Cortés.mp4": b"x"})
    t = {x["id"]: x for x in biblioteca.lista(cfg, None)}
    assert t["bien"]["titulo"] == "Cortés" and t["a_mano"]["titulo"] == "La caida"
    assert biblioteca.detalle(cfg, "a_mano")["videos"][0]["archivo"] == "La caida.mp4"


def test_duracion_en_cache(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path); c = _carpeta(cfg, "v", {"short1.mp4": b"x"}); llamadas = []
    monkeypatch.setattr(biblioteca, "_ffprobe", lambda cfg, r: llamadas.append(r) or 30.0)
    assert biblioteca.duracion(cfg, c / "short1.mp4") == biblioteca.duracion(cfg, c / "short1.mp4") == 30.0 and len(llamadas) == 1


def test_haciendose_muestra_porcentaje(cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola; monkeypatch.setenv("MOTOR_FALSO_PAUSA", "0.2")
    pid = proyecto_mini(cfg); t = cola.agregar(pid, "dibujos"); espera_progreso(t)
    h = {x["id"]: x for x in biblioteca.lista(cfg, cola)}[pid]["haciendose"]
    assert h["fase"] == "dibujos" and 0 <= h["porcentaje"] <= 100


def test_detalle_con_paquetes(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    _carpeta(cfg, "v", {"Casa.mp4": b"x", "short1.mp4": b"x", "miniatura.png": b"x",
                        "paquete_largo.json": json.dumps({"titulo": "Casa", "descripcion": "D", "etiquetas": ["a"]}),
                        "paquete_short1.json": json.dumps({"titulo": "Casa corta", "descripcion": "d", "etiquetas": ["b"]})})
    d = biblioteca.detalle(cfg, "v")
    assert [(v["nombre"], v["archivo"]) for v in d["videos"]] == [("Largo", "Casa.mp4"), ("Short 1", "short1.mp4")]
    assert [p["titulo"] for p in d["paquetes"]] == ["Casa", "Casa corta"]


def test_video_con_saltos(tmp_path):            # rangos HTTP: poder adelantar en el reproductor
    c = cliente_de_prueba(tmp_path); _carpeta(c.app.state.cfg, "v", {"short1.mp4": bytes(range(100))})
    r = c.get("/api/proyectos/v/archivo/short1.mp4", headers={"range": "bytes=0-9"})
    assert r.status_code == 206 and r.content == bytes(range(10)) and r.headers["content-range"] == "bytes 0-9/100"


def test_abrir(tmp_path, monkeypatch):
    abiertos = []; monkeypatch.setattr(sistema, "_lanzar", abiertos.append)
    c = cliente_de_prueba(tmp_path); cfg = c.app.state.cfg; _carpeta(cfg, "v", {"short1.mp4": b"x"})
    assert c.post("/api/abrir", json={"que": "archivo", "id": "v", "archivo": "short1.mp4"}).status_code == 200
    c.post("/api/abrir", json={"que": "carpeta", "id": "v"}); c.post("/api/abrir", json={"que": "videos"})
    assert abiertos == [videos(cfg) / "v" / "short1.mp4", videos(cfg) / "v", videos(cfg)]
    assert c.post("/api/abrir", json={"que": "archivo", "id": "v", "archivo": "../../x"}).status_code == 404


def test_abrir_no_ejecuta_programas(tmp_path, monkeypatch):
    abiertos = []; monkeypatch.setattr(sistema, "_lanzar", abiertos.append)
    c = cliente_de_prueba(tmp_path); _carpeta(c.app.state.cfg, "v", {"hola.bat": "echo hola"})
    assert c.post("/api/abrir", json={"que": "archivo", "id": "v", "archivo": "hola.bat"}).status_code == 422 and abiertos == []
