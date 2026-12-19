"""Cola de trabajos: de a uno, con avance, errores entendibles, cancelar de verdad, eventos e informe."""
import asyncio
import getpass
import json
import queue
import time
from pathlib import Path

import pytest

from app.proyectos import carpeta
from app.trabajos import Cola, Ocupado, eventos_sse, informe, ordenes
from conftest import MOTOR_FALSO, cfg_de_prueba, cliente_de_prueba, esperar, proyecto_mini


def espera_a_que_exista(ruta: Path, seg: float = 10) -> None:
    limite = time.time() + seg
    while not ruta.exists():
        assert time.time() < limite, f"no apareció {ruta}"
        time.sleep(0.05)


def vaciar(q: queue.Queue) -> list:
    sal = []
    while True:
        try:
            sal.append(q.get_nowait())
        except queue.Empty:
            return sal


@pytest.fixture
def cfg(cfg_y_cola): return cfg_y_cola[0]


@pytest.fixture
def cola(cfg_y_cola): return cfg_y_cola[1]


def test_dibujos_hace_dibujos_y_miniatura(cfg, cola):
    pid = proyecto_mini(cfg); t = esperar(cola.agregar(pid, "dibujos"))
    assert t.estado == "hecho" and (carpeta(cfg, pid) / "miniatura_v3.png").exists()
    log = t.registro.read_text("utf-8"); assert log.index("imagen") < log.index("miniatura 1/3")


def test_uno_a_la_vez(cfg, cola, monkeypatch):
    monkeypatch.setenv("MOTOR_FALSO_PAUSA", "0.05")
    a, b = proyecto_mini(cfg, "Uno"), proyecto_mini(cfg, "Dos")
    ta, tb = cola.agregar(a, "voz"), cola.agregar(b, "voz")
    assert tb.estado == "en_cola" and tb.dict()["posicion"] == 1
    esperar(ta); esperar(tb)
    assert ta.fin <= tb.inicio


def test_mismo_proyecto_dos_veces(cfg, cola):
    pid = proyecto_mini(cfg); cola.agregar(pid, "voz")
    with pytest.raises(Ocupado):
        cola.agregar(pid, "revisar")


def test_error_con_mensaje(cfg, cola):
    pid = proyecto_mini(cfg); (carpeta(cfg, pid) / "falla_voz").touch()
    t = esperar(cola.agregar(pid, "voz"))
    assert t.estado == "error" and t.mensaje == "El motor de voz terminó con código 1"


def test_cancelar_mata_al_motor_y_a_sus_hijos(cfg, cola, monkeypatch, tmp_path):
    latido = tmp_path / "latido"; monkeypatch.setenv("MOTOR_FALSO_LATIDO", str(latido)); monkeypatch.setenv("MOTOR_FALSO_PAUSA", "1")
    pid = proyecto_mini(cfg); t = cola.agregar(pid, "voz")
    espera_a_que_exista(latido.with_name("latido.hijo"))
    assert cola.cancelar(t.id) and esperar(t).estado == "cancelado"
    time.sleep(0.5); antes = (latido.read_text(), latido.with_name("latido.hijo").read_text()); time.sleep(0.5)
    assert (latido.read_text(), latido.with_name("latido.hijo").read_text()) == antes


def test_eventos_de_avance(cfg, cola):
    q = cola.escuchar(); t = esperar(cola.agregar(proyecto_mini(cfg), "dibujos"))
    vistos = [e["trabajo"] for e in vaciar(q)]
    assert vistos[0]["estado"] == "en_cola" and vistos[-1]["estado"] == "hecho"
    assert any((v["progreso"] or {}).get("fase") == "dibujos" for v in vistos)


def test_informe_sin_datos_personales(cfg, cola):
    pid = proyecto_mini(cfg); (carpeta(cfg, pid) / "falla_voz").touch()
    texto = informe(esperar(cola.agregar(pid, "voz")))
    assert "Explicador Studio" in texto and str(Path.home()) not in texto and getpass.getuser() not in texto


def test_informe_sin_la_carpeta_de_datos(tmp_path):
    cfg = cfg_de_prueba(tmp_path / "Maria Perez"); cola = Cola(cfg, motor=MOTOR_FALSO); pid = proyecto_mini(cfg)
    (carpeta(cfg, pid) / "falla_voz").write_text(f"No se pudo leer {carpeta(cfg, pid)}", "utf-8")
    texto = informe(esperar(cola.agregar(pid, "voz"))); cola.apagar()
    assert "No se pudo leer <datos>" in texto and "Maria Perez" not in texto


def test_motor_con_consola_aunque_la_app_corra_con_pythonw(tmp_path, monkeypatch):
    bin_ = tmp_path / "bin"; bin_.mkdir(); (bin_ / "pythonw.exe").write_bytes(b""); (bin_ / "python.exe").write_bytes(b"")
    monkeypatch.setattr("sys.executable", str(bin_ / "pythonw.exe"))
    cola = Cola(cfg_de_prueba(tmp_path)); cola.apagar()
    assert cola.motor[0] == str(bin_ / "python.exe")


def test_rutas_con_espacios_y_tildes(tmp_path):
    cfg = cfg_de_prueba(tmp_path / "Mis vídeos ñ"); cola = Cola(cfg, motor=MOTOR_FALSO)
    assert esperar(cola.agregar(proyecto_mini(cfg), "revisar")).estado == "hecho"; cola.apagar()


def test_ordenes_de_listo(tmp_path):
    c = tmp_path / "v"; c.mkdir()
    assert ordenes("listo", c, {})[0][0] == "miniatura"
    (c / "miniatura.png").write_bytes(b"x")
    assert [o[0] for o in ordenes("listo", c, {})] == ["largo", "shorts", "paquetes"]


def test_eventos_sse_empieza_con_la_lista(cola):
    async def primero():
        gen = eventos_sse(cola, desconectado=lambda: asyncio.sleep(0, result=False), saliendo=lambda: False)
        try:
            return await anext(gen)
        finally:
            await gen.aclose()
    p = asyncio.run(primero())
    assert p.startswith("data: ") and json.loads(p[6:])["tipo"] == "lista"


def test_eventos_sse_termina_al_salir(cola):
    async def todos():
        return [x async for x in eventos_sse(cola, desconectado=lambda: asyncio.sleep(0, result=False), saliendo=lambda: True)]
    assert len(asyncio.run(asyncio.wait_for(todos(), 5))) == 1      # la lista inicial y se corta


def test_api_trabajos(tmp_path):
    cola = Cola(cfg_de_prueba(tmp_path), motor=MOTOR_FALSO); c = cliente_de_prueba(tmp_path, cola=cola)
    pid = proyecto_mini(cola.cfg)
    r = c.post(f"/api/proyectos/{pid}/trabajos", json={"tipo": "voz"}); assert r.status_code == 202
    assert c.post(f"/api/proyectos/{pid}/trabajos", json={"tipo": "voz"}).status_code == 409
    esperar(cola.actual() or cola.de_proyecto(pid))
    assert c.get(f"/api/proyectos/{pid}").json()["trabajo"]["estado"] == "hecho"
    cola.apagar()


def test_estimados_por_paso(tmp_path):
    from app import estimar
    c = cliente_de_prueba(tmp_path); cfg = c.app.state.cfg; pid = proyecto_mini(cfg)
    assert c.get(f"/api/proyectos/{pid}/estimados").json() == {}  # sin guion revisado todavía
    assert c.put(f"/api/proyectos/{pid}/guion", json={"yaml": (carpeta(cfg, pid) / "guion.yaml").read_text("utf-8")}).json()["ok"]
    e = c.get(f"/api/proyectos/{pid}/estimados").json()
    g = json.loads((carpeta(cfg, pid) / "guion.json").read_text("utf-8"))
    assert set(e) == {"dibujos", "voz", "revisar", "listo", "todo"} and e["dibujos"] == estimar.segundos("dibujos", g) > 0


def test_liviana_pide_un_solo_candidato():
    assert ordenes("dibujos", Path("x"), {}, semillas=(11,))[0] == ["dibujos", "x", "11"]
    assert ordenes("dibujos", Path("x"), {})[0] == ["dibujos", "x", "11", "12"]


def test_cola_usa_las_semillas_del_nivel(tmp_path):
    cfg = cfg_de_prueba(tmp_path, dibujos_calidad="liviana")
    pid = proyecto_mini(cfg)
    cola = Cola(cfg, motor=MOTOR_FALSO)
    t = esperar(cola.agregar(pid, "dibujos"))
    assert "$ dibujos 11  (" in t.registro.read_text("utf-8")


# --- solo un short ------------------------------------------------------------------------------------------------------

def test_ordenes_de_un_short():
    short = {"tipo": "short"}
    assert ordenes("listo", Path("x"), short) == [["shorts", "x"], ["paquetes", "x"]]
    assert ordenes("dibujos", Path("x"), short) == [["dibujos", "x", "11", "12"]]   # sin miniatura


def test_motor_falso_todo_de_short(cfg, cola):
    import shutil

    from app import proyectos
    from conftest import DATOS
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", tipo="short")
    c = carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_short" / "guion.yaml", c / "guion.yaml")
    for tipo in ("dibujos", "listo", "todo"):
        t = esperar(cola.agregar(pid, tipo))
        assert t.estado == "hecho", (tipo, t.mensaje)
        assert "miniatura" not in t.registro.read_text("utf-8") and "largo" not in t.registro.read_text("utf-8"), tipo
    assert sorted(f.name for f in c.glob("*.mp4")) == ["short1.mp4"]
    assert sorted(f.name for f in c.glob("paquete_*.json")) == ["paquete_short1.json"]
