"""Pedirle un cambio a Claude y ver «Lo que hizo Claude»."""
import json
import shutil

from app import proyectos
from conftest import DATOS, cliente_de_prueba, config_claude_falso, esperar, llamadas_claude


def _con_guion(cfg):
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra", shorts=1)
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", proyectos.carpeta(cfg, pid) / "guion.yaml")
    return pid


def _trabajo(cola, r):
    return next(x for x in cola._todos if x.id == r.json()["id"])


def test_pedir_un_cambio_de_un_plano(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _con_guion(cfg)
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "Que diga que la casa era roja.", "bloque": "largo", "n": 3})
    assert r.status_code == 202
    t = esperar(_trabajo(cola, r), 30)
    assert t.estado == "hecho", t.mensaje
    l = llamadas_claude(tmp_path)[-1]
    assert l["encargo"] == "cambio" and proyectos.leer(cfg, pid)["claude"]["sesion"] == "ses-1"
    g = json.loads((proyectos.carpeta(cfg, pid) / "guion.json").read_text("utf-8"))
    assert g["escenas"][2]["t"] == "Que diga que la casa era roja."
    info = c.get(f"/api/proyectos/{pid}/claude").json()
    assert info["ultimo_cambio"]["planos_cambiados"] == ["largo:3"] and info["hecho"][-1]["fase"] == "cambio"
    assert info["ultimo_cambio"]["pedido"] == "Que diga que la casa era roja."
    assert set(info) == {"hecho", "a_mano", "dibujos_claude", "pausa_hasta", "ultimo_cambio", "seguir"}
    assert proyectos.leer(cfg, pid)["estado"]["voz"] == "pendiente"     # lo cambiado queda por rehacer


def test_cambio_sin_texto_o_sin_guion(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _con_guion(cfg)
    assert c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "  "}).json()["mensaje"] == "Escribe qué quieres cambiar."
    assert c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "x", "bloque": "../x", "n": 1}).status_code == 422
    vacio = proyectos.nuevo(cfg, "Otro", "fronteras")
    r = c.post(f"/api/proyectos/{vacio}/claude/cambio", json={"pedido": "algo"})
    t = esperar(_trabajo(cola, r), 30)
    assert t.estado == "error" and t.mensaje == "Primero hace falta un guion."


def test_cambio_pedido_sobre_un_texto_a_mano_se_queda(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _con_guion(cfg)
    c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 3, "texto": "Mi texto del plano tres."})
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "Otra cosa en el plano tres.", "bloque": "largo", "n": 3})
    assert esperar(_trabajo(cola, r), 30).estado == "hecho"
    assert proyectos.a_mano(proyectos.leer(cfg, pid))["planos"] == [{"bloque": "largo", "n": 3, "t": "Otra cosa en el plano tres."}]


def test_sin_claude_no_se_pide_el_cambio(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True)
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _con_guion(cfg)
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "algo"})
    assert r.status_code == 422 and r.json()["mensaje"] == "Claude Code no tiene la sesión iniciada."


def test_cambio_sin_cuota_no_sigue_solo(tmp_path, cfg_y_cola, monkeypatch):
    import time
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _con_guion(cfg)
    hasta = int(time.time()) + 600
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{hasta}", limite_encargo="cambio")
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "algo"})
    t = esperar(_trabajo(cola, r), 30)
    assert t.estado == "pausado" and "Vuelve a pedir el cambio después de las" in t.mensaje
    assert t.reanudar_en is None and not cola._temporizadores        # no arranca un trabajo «auto» que nadie pidió
    assert (proyectos.leer(cfg, pid).get("claude") or {}).get("pausa_hasta") is None   # ni lo ofrece al volver


def _hecho_a_mano(cfg, cola):
    pid = _con_guion(cfg)
    t = esperar(cola.agregar(pid, "todo"), 60)
    assert t.estado == "hecho", t.mensaje
    return pid


def test_rehacer_tras_un_cambio_en_un_video_a_mano_revisa_solo_lo_cambiado(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _hecho_a_mano(cfg, cola)
    carpeta = proyectos.carpeta(cfg, pid)
    antes = (carpeta / "miniatura.png").read_bytes()
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "Que diga que la casa era roja.", "bloque": "largo", "n": 3})
    assert esperar(_trabajo(cola, r), 30).estado == "hecho"
    t = esperar(cola.agregar(pid, "auto"), 60)                        # «Rehacer lo que cambió»
    assert t.estado == "hecho", t.mensaje
    assert json.loads((carpeta / "trabajo" / "claude" / "cambiados.json").read_text("utf-8")) == ["largo:3"]
    assert "miniatura" not in [l["encargo"] for l in llamadas_claude(tmp_path)]
    assert (carpeta / "miniatura.png").read_bytes() == antes


def test_cambiar_el_texto_de_la_miniatura_la_vuelve_a_hacer(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = proyectos.nuevo(cfg, "", "fronteras", aleatorio=True, duracion="muestra", shorts=1, area="historia")
    assert esperar(cola.agregar(pid, "auto"), 60).estado == "hecho"
    carpeta = proyectos.carpeta(cfg, pid)
    antes = (carpeta / "miniatura.png").read_bytes()
    config_claude_falso(tmp_path, monkeypatch, cambio_miniatura=["OTRA CASA", "EN EL MAPA"])
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "Cambia el texto de la miniatura."})
    assert esperar(_trabajo(cola, r), 30).estado == "hecho"
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje
    assert (carpeta / "miniatura.png").read_bytes() != antes
    assert [l["encargo"] for l in llamadas_claude(tmp_path)].count("miniatura") == 2


def test_montar_rehace_la_miniatura_si_cambio_su_texto(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    c = cliente_de_prueba(tmp_path, cola=cola)
    pid = _hecho_a_mano(cfg, cola)
    config_claude_falso(tmp_path, monkeypatch, cambio_miniatura=["OTRA CASA", "EN EL MAPA"])
    r = c.post(f"/api/proyectos/{pid}/claude/cambio", json={"pedido": "Cambia el texto de la miniatura."})
    assert esperar(_trabajo(cola, r), 30).estado == "hecho"
    t = esperar(cola.agregar(pid, "listo"), 60)
    assert t.estado == "hecho", t.mensaje
    assert "$ miniatura" in t.registro.read_text("utf-8")
