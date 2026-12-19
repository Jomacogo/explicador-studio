"""Ajustes del programa, opciones de cada video y lo que la persona eligió o escribió a mano."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import ajustes, componentes, proyectos
from app.equipo import Equipo, Tarjeta
from conftest import cfg_de_prueba, cliente_de_prueba, proyecto_mini
from motor import config

EQUIPO_4060 = Equipo("Windows 11", True, 32768, 200_000,
                     [Tarjeta("nvidia", "NVIDIA GeForce RTX 4060 Ti", 8188, "617.14", 8.9, False)])
EQUIPO_6GB = Equipo("Windows 11", True, 16384, 200_000, [Tarjeta("nvidia", "NVIDIA GeForce RTX 3050", 6144, "560", 8.6, False)])


def test_ajustes_por_defecto_y_guardados(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    assert ajustes.leer(cfg) == {"area_canal": "", "duracion": "medio", "shorts": 2}
    ajustes.guardar(cfg, area_canal="historia y mitos", otra="x")
    assert json.loads((cfg.datos / "ajustes.json").read_text("utf-8")) == {"area_canal": "historia y mitos", "duracion": "medio", "shorts": 2}


def test_dos_cambios_casi_juntos_no_se_pisan(tmp_path, monkeypatch):
    """Entre leer y escribir de un cambio entra otro entero: se quedan los dos."""
    cfg, de_verdad = cfg_de_prueba(tmp_path), config.cambiar_ajustes

    def con_otro_en_medio(datos, cambio):
        monkeypatch.setattr(config, "cambiar_ajustes", de_verdad)
        ajustes.guardar(cfg, duracion="corto")
        return de_verdad(datos, cambio)
    monkeypatch.setattr(config, "cambiar_ajustes", con_otro_en_medio)
    assert ajustes.guardar(cfg, area_canal="ciencia") == {"area_canal": "ciencia", "duracion": "corto", "shorts": 2}
    assert ajustes.leer(cfg) == {"area_canal": "ciencia", "duracion": "corto", "shorts": 2}


def test_voz_y_dibujos_casi_juntos_no_se_pisan(tmp_path, monkeypatch):
    c = cliente_de_prueba(tmp_path)
    c.app.state.equipo = EQUIPO_4060
    de_verdad = ajustes.completo

    def lento(app):
        d = de_verdad(app)
        time.sleep(0.3)   # el otro pedido llega antes de que este escriba
        return d
    monkeypatch.setattr(ajustes, "completo", lento)
    with ThreadPoolExecutor(2) as hilos:
        r = list(hilos.map(lambda d: c.put("/api/ajustes", json=d).status_code, [{"voz_modelo": "pequena"}, {"dibujos_calidad": "media"}]))
    d = de_verdad(c.app)
    assert r == [200, 200] and (d["voz_modelo"], d["dibujos_calidad"]) == ("pequena", "media")


def test_nuevo_aleatorio_con_opciones(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "", "fronteras", aleatorio=True, duracion="muestra", shorts=1, area="historia")
    assert pid.endswith("_al-azar")
    p = proyectos.leer(cfg, pid)
    assert p["aleatorio"] is True and p["tema"] == "" and p["area"] == "historia"
    assert p["opciones"] == {"duracion": "muestra", "palabras": [120, 160], "shorts": 1}
    assert proyectos.palabras_de(cfg, "fronteras", "medio") == [950, 1150]


def test_nuevo_rechaza_opciones_malas(tmp_path):
    c = cliente_de_prueba(tmp_path)
    assert c.post("/api/proyectos", json={"tema": "x", "estilo": "fronteras", "duracion": "medio", "shorts": 4}).json()["mensaje"] == "Elige de 0 a 3 shorts."
    assert c.post("/api/proyectos", json={"tema": "x", "estilo": "fronteras", "duracion": "eterna", "shorts": 1}).json()["mensaje"] == "Esa duración no existe."
    assert c.post("/api/proyectos", json={"tema": "", "estilo": "fronteras", "aleatorio": True}).status_code == 201


def test_lo_que_hace_la_persona_queda_a_mano(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = proyecto_mini(cfg)
    from conftest import esperar
    esperar(cola.agregar(pid, "dibujos"))
    nombre = c.get(f"/api/proyectos/{pid}/dibujos").json()[0]["nombre"]
    c.put(f"/api/proyectos/{pid}/elegidos", json={"cambios": {nombre: 12}})
    c.post(f"/api/proyectos/{pid}/elegidos/al-azar")
    c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 1, "texto": "Texto mío."})
    c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 1, "texto": "Texto mío, otra vez."})
    c.put(f"/api/proyectos/{pid}/miniatura", json={"archivo": "miniatura_v2.png"})
    assert proyectos.a_mano(proyectos.leer(cfg, pid)) == {
        "dibujos": [nombre], "planos": [{"bloque": "largo", "n": 1, "t": "Texto mío, otra vez."}], "miniatura": True}


def test_los_avisos_miden_la_duracion_elegida(tmp_path):
    import shutil
    from conftest import DATOS
    c = cliente_de_prueba(tmp_path)
    pid = c.post("/api/proyectos", json={"tema": "x", "estilo": "fronteras", "duracion": "muestra", "shorts": 1}).json()["id"]
    cfg = c.app.state.cfg
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", proyectos.carpeta(cfg, pid) / "guion.yaml")
    assert c.get(f"/api/proyectos/{pid}/guion").json()["avisos"] == []


def test_actualizar_no_pierde_cambios_a_la_vez(tmp_path):
    import threading
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "x", "fronteras")
    hilos = [threading.Thread(target=proyectos.marcar_a_mano, args=(cfg, pid), kwargs={"dibujos": [f"d{k}"]}) for k in range(20)]
    [h.start() for h in hilos]
    [h.join() for h in hilos]
    assert len(proyectos.a_mano(proyectos.leer(cfg, pid))["dibujos"]) == 20


def test_rutas_de_ajustes(tmp_path):
    c = cliente_de_prueba(tmp_path)
    solo = lambda r: {k: r.json()[k] for k in ("area_canal", "duracion", "shorts")}
    assert solo(c.get("/api/ajustes")) == {"area_canal": "", "duracion": "medio", "shorts": 2}
    assert solo(c.put("/api/ajustes", json={"area_canal": "  finanzas  ", "shorts": 1})) == {"area_canal": "finanzas", "duracion": "medio", "shorts": 1}
    assert c.put("/api/ajustes", json={"duracion": "eterna"}).json()["mensaje"] == "Esa duración no existe."
    assert c.put("/api/ajustes", json={"shorts": 7}).json()["mensaje"] == "Elige de 0 a 3 shorts."


# --- voz, calidad de los dibujos y fotos ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def equipo_fijo(monkeypatch):
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_4060)


def test_ajustes_trae_creditos_y_version(tmp_path):
    from app import VERSION
    c = cliente_de_prueba(tmp_path)
    r = c.get("/api/ajustes").json()
    assert r["creditos"] == "Hecho por José M. Correa (Jomacogo)"
    assert r["repositorio"] == "https://github.com/Jomacogo/explicador-studio" and r["version"] == VERSION
    assert (r["voz_modelo"], r["dibujos_calidad"], r["fotos_archivo"]) == ("grande", "completa", True)
    assert r["carpeta_videos"] == str(c.app.state.cfg.datos / "videos")
    assert r["recomendado"] == {"dibujos": "completa", "voz": "grande"} and r["avisos"] == []


def test_cambiar_voz_se_guarda_para_el_motor(tmp_path):
    c = cliente_de_prueba(tmp_path)
    cfg = c.app.state.cfg
    assert c.put("/api/ajustes", json={"voz_modelo": "pequena"}).json()["voz_modelo"] == "pequena"
    assert cfg.voz_modelo == "pequena" and config.cargar(cfg.datos).voz_modelo == "pequena"
    c.put("/api/ajustes", json={"voz_modelo": "grande", "fotos_archivo": False})   # y se puede volver a lo de fábrica
    assert config.cargar(cfg.datos).voz_modelo == "grande" and config.cargar(cfg.datos).fotos_archivo is False


def test_guardar_el_canal_no_borra_lo_que_anoto_el_instalador(tmp_path):
    """Los dos escriben en ajustes.json: perder «motores» dejaría el programa sin saber dónde están los modelos."""
    cfg = cfg_de_prueba(tmp_path)
    config.cambiar(cfg, tarjeta="amd", vram_mb=24560)
    ajustes.guardar(cfg, area_canal="historia")
    assert config.cargar(cfg.datos).tarjeta == "amd" and ajustes.leer(cfg)["area_canal"] == "historia"
    config.cambiar(cfg, voz_modelo="pequena")
    assert ajustes.leer(cfg)["area_canal"] == "historia"


def test_no_cambia_voz_con_trabajo_en_marcha(tmp_path, cfg_y_cola, monkeypatch):
    _, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    monkeypatch.setattr(cola, "ocupada", lambda: True)
    r = c.put("/api/ajustes", json={"dibujos_calidad": "media", "area_canal": "no se guarda a medias"})
    assert r.status_code == 409
    assert r.json()["mensaje"] == "Espera a que termine el trabajo en marcha para cambiar la voz o los dibujos."
    assert c.get("/api/ajustes").json()["area_canal"] == "" and cola.cfg.dibujos_calidad == "completa"
    assert c.put("/api/ajustes", json={"area_canal": "historia"}).status_code == 200
    assert c.put("/api/ajustes", json={"dibujos_calidad": "completa", "shorts": 1}).status_code == 200   # no cambia nada


@pytest.mark.parametrize("malo", [{"voz_modelo": "enorme"}, {"dibujos_calidad": ["media"]}, {"fotos_archivo": "no"}])
def test_valor_raro_rechazado(tmp_path, malo):
    c = cliente_de_prueba(tmp_path)
    r = c.put("/api/ajustes", json={**malo, "area_canal": "no se guarda a medias"})
    assert r.status_code == 422 and r.json()["mensaje"]
    assert c.get("/api/ajustes").json()["area_canal"] == ""


def test_avisa_si_no_alcanza_la_memoria(tmp_path, monkeypatch):
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_6GB)
    r = cliente_de_prueba(tmp_path).put("/api/ajustes", json={"dibujos_calidad": "completa"}).json()
    assert len(r["avisos"]) == 1 and "6 GB" in r["avisos"][0]


def test_lo_que_la_persona_elige_manda_sobre_lo_recomendado(tmp_path, monkeypatch):
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_6GB)
    c = cliente_de_prueba(tmp_path)
    assert c.get("/api/ajustes").json()["dibujos_calidad"] == "media"   # sin estrenar: lo que se va a instalar
    c.put("/api/ajustes", json={"dibujos_calidad": "completa"})
    assert c.get("/api/componentes").json()["elegido"] == {"dibujos": "completa", "voz": "pequena"}
