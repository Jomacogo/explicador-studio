"""Vueltas de Claude (rehacer dibujos, revisar otra vez), lo elegido a mano y respuestas que no sirven."""
import json
import shutil

from app import automatico, elegir, proyectos
from conftest import DATOS, cliente_de_prueba, config_claude_falso, esperar, llamadas_claude


def _enc(tmp_path):
    return [l["encargo"] for l in llamadas_claude(tmp_path)]


def _nuevo(cfg):
    return proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra", shorts=1)


def test_claude_pide_rehacer_un_dibujo(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, rehacer=["casa"])
    pid = _nuevo(cfg)
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje
    reg = t.registro.read_text("utf-8")
    assert "--solo casa" in reg and _enc(tmp_path).count("elegir_dibujos") == 2


def test_rehacer_tiene_tope_de_dos_vueltas(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, rehacer_siempre=["casa"])
    pid = _nuevo(cfg)
    assert esperar(cola.agregar(pid, "auto"), 60).estado == "hecho"
    assert _enc(tmp_path).count("elegir_dibujos") == 3
    c = proyectos.carpeta(cfg, pid)
    assert "casa" in json.loads((c / "elegidos.json").read_text("utf-8"))
    assert any("primer candidato de casa" in h["texto"] for h in automatico.hecho(c))


def test_lo_elegido_a_mano_no_lo_cambia_claude(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _nuevo(cfg)
    carpeta = proyectos.carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", carpeta / "guion.yaml")
    esperar(cola.agregar(pid, "dibujos"))
    c.put(f"/api/proyectos/{pid}/elegidos", json={"cambios": {"casa": 11}})   # el falso elegiría la 12
    assert esperar(cola.agregar(pid, "auto"), 60).estado == "hecho"
    assert json.loads((carpeta / "elegidos.json").read_text("utf-8"))["casa"] == 11
    assert "casa" in json.loads((carpeta / "trabajo" / "claude" / "fijos.json").read_text("utf-8"))["dibujos"]


def test_texto_escrito_a_mano_vuelve_si_claude_lo_cambia(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _nuevo(cfg)
    carpeta = proyectos.carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", carpeta / "guion.yaml")
    c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 1, "texto": "Mi frase sobre una casa, escrita a mano."})   # «@una casa» del título sigue en la frase
    config_claude_falso(tmp_path, monkeypatch, tocar_fijo=True)
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje
    g = json.loads((carpeta / "guion.json").read_text("utf-8"))
    assert g["escenas"][0]["t"] == "Mi frase sobre una casa, escrita a mano."
    assert any(h["texto"].startswith("Puse otra vez tu texto en el plano 1") for h in automatico.hecho(carpeta))


def test_revisar_rehace_solo_lo_cambiado(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, revisar={"bloque": "largo", "n": 3, "t": "Otra frase para el plano tres."})
    pid = _nuevo(cfg)
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho" and _enc(tmp_path).count("revisar") == 2
    c = proyectos.carpeta(cfg, pid)
    assert json.loads((c / "trabajo" / "claude" / "cambiados.json").read_text("utf-8")) == ["largo:3"]
    assert t.registro.read_text("utf-8").count("$ revisar") == 2
    assert proyectos.leer(cfg, pid)["estado"]["voz"] == "hecho"


def test_respuesta_rara_de_claude_no_tumba_el_trabajo(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, mal_json=["elegir_dibujos", "miniatura"])
    pid = _nuevo(cfg)
    assert esperar(cola.agregar(pid, "auto"), 60).estado == "hecho"
    c = proyectos.carpeta(cfg, pid)
    assert all(d["elegido"] == d["candidatos"][0]["semilla"] for d in elegir.lista(cfg, pid))
    assert sum("no respondió bien" in h["texto"] for h in automatico.hecho(c)) == 2


def test_revision_que_rompe_el_guion_vuelve_a_claude(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, revisar={"bloque": "largo", "n": 2, "t": "Otra frase para el plano dos."},
                        corregido=str(DATOS / "guion_auto" / "guion.yaml"))
    pid = _nuevo(cfg)
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje        # «@nunca vivió nadie» ya no se decía: Claude lo arregló
    assert _enc(tmp_path).count("corregir") == 1


def _cuando(cond, s=30):
    import time
    limite = time.time() + s
    while not cond():
        assert time.time() < limite, "no pasó a tiempo"
        time.sleep(0.05)


def test_lo_que_eliges_mientras_claude_elige_se_queda(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _nuevo(cfg)
    carpeta = proyectos.carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", carpeta / "guion.yaml")
    esperar(cola.agregar(pid, "dibujos"))
    config_claude_falso(tmp_path, monkeypatch, pausa=2)              # cada encargo tarda: la persona elige mientras
    t = cola.agregar(pid, "auto")
    _cuando(lambda: "elegir_dibujos" in _enc(tmp_path))
    c.put(f"/api/proyectos/{pid}/elegidos", json={"cambios": {"casa": 11}})          # el falso elegirá la 12
    _cuando(lambda: "miniatura" in _enc(tmp_path))
    v3 = (carpeta / "miniatura_v3.png").read_bytes()
    c.put(f"/api/proyectos/{pid}/miniatura", json={"archivo": "miniatura_v3.png"})   # el falso elegirá la v2
    assert esperar(t, 90).estado == "hecho", t.mensaje
    assert json.loads((carpeta / "elegidos.json").read_text("utf-8"))["casa"] == 11
    assert "casa" not in proyectos.leer(cfg, pid)["claude"].get("dibujos", {})
    assert (carpeta / "miniatura.png").read_bytes() == v3


def test_dibujo_que_claude_cambia_en_la_revision_se_vuelve_a_elegir(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, revisar_dibujo={
        "nombre": "rio", "p": "a wide blue river with round stones and tall grass, empty scene without people"})
    pid = _nuevo(cfg)
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje
    assert _enc(tmp_path).count("elegir_dibujos") == 2 and _enc(tmp_path).count("revisar") == 2
    c = proyectos.carpeta(cfg, pid)
    assert set(json.loads((c / "trabajo" / "claude" / "candidatos.json").read_text("utf-8"))) == {"rio"}


def test_dibujo_elegido_a_mano_no_cambia_aunque_claude_toque_su_descripcion(tmp_path, cfg_y_cola, monkeypatch):
    import yaml
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _nuevo(cfg)
    carpeta = proyectos.carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", carpeta / "guion.yaml")
    esperar(cola.agregar(pid, "dibujos"))
    c.put(f"/api/proyectos/{pid}/elegidos", json={"cambios": {"casa": 11}})
    config_claude_falso(tmp_path, monkeypatch, revisar_dibujo={
        "nombre": "casa", "p": "a tall red house with two floors on a hill, empty scene without people"})
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje
    g = yaml.safe_load((carpeta / "guion.yaml").read_text("utf-8"))
    assert g["dibujos"]["casa"]["p"].startswith("a small white house")
    assert json.loads((carpeta / "elegidos.json").read_text("utf-8"))["casa"] == 11
    assert any("Dejé como estaba el dibujo casa" in h["texto"] for h in automatico.hecho(carpeta))


def test_rehacer_varios_dibujos_da_semillas_nuevas_a_todos(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, rehacer=["casa", "rio"], rehacer_cambia_prompt=True)
    pid = _nuevo(cfg)
    assert esperar(cola.agregar(pid, "auto"), 60).estado == "hecho"
    crudo = proyectos.carpeta(cfg, pid) / "trabajo" / "dibujos" / "crudo"
    assert list(crudo.glob("rio_13_*.png")), sorted(f.name for f in crudo.glob("rio_*"))
