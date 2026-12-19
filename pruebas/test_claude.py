"""El puente con Claude Code: argumentos encerrados, estado, avisos de cuota y el Claude de mentira."""
import json
from datetime import datetime

import pytest

from app import claude
from conftest import CLAUDE_FALSO, DATOS, config_claude_falso


def test_argumentos_encerrados_y_sin_saltarse_permisos(tmp_path):
    a = claude.argumentos(tmp_path / "i.md", sesion="ses-9", esquema={"type": "object"})
    for x in ["-p", "--restricted", "--strict-mcp-config", "dontAsk", "--append-system-prompt-file", "stream-json"]:
        assert x in a
    assert a[a.index("--tools") + 1] == "Read,Write,Edit,Glob,Grep,WebSearch,WebFetch"
    assert a[a.index("--resume") + 1] == "ses-9" and json.loads(a[a.index("--json-schema") + 1]) == {"type": "object"}
    assert not any("skip-permissions" in x or "bypass" in x or x == "--add-dir" for x in a)


def test_solo_puede_escribir_el_guion(tmp_path):
    a = claude.argumentos(tmp_path / "i.md")
    permitidas = a[a.index("--allowedTools") + 1:a.index("--permission-mode")]
    assert permitidas == ["Read", "Glob", "Grep", "WebSearch", "WebFetch", "Edit(./guion.yaml)"]


def test_estado_listo_y_mensajes(tmp_path, monkeypatch):
    assert claude.estado(CLAUDE_FALSO, fresco=True) == {"listo": True, "instalado": True, "sesion": True, "version": "9.9.9", "mensaje": None}
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True)
    assert claude.estado(CLAUDE_FALSO, fresco=True)["mensaje"] == "Claude Code no tiene la sesión iniciada."
    config_claude_falso(tmp_path, monkeypatch, sin_restricted=True)
    assert claude.estado(CLAUDE_FALSO, fresco=True)["mensaje"] == "Tu Claude Code es muy viejo: actualízalo para usarlo aquí."
    assert claude.estado(None)["mensaje"] == "Claude Code no está instalado en este equipo."


@pytest.mark.parametrize("texto,ahora,esperado", [
    ("Claude AI usage limit reached|1797530400", datetime(2026, 12, 17, 10), (True, 1797530400.0)),
    ("You've hit your limit · resets 3pm (America/Bogota)", datetime(2026, 12, 17, 10), (True, datetime(2026, 12, 17, 15).timestamp())),
    ("You've hit your limit · resets 1am", datetime(2026, 12, 17, 23), (True, datetime(2026, 12, 18, 1).timestamp())),
    ("Usage limit reached", datetime(2026, 12, 17, 10), (True, None)),
    ("Todo bien", datetime(2026, 12, 17, 10), (False, None)),
])
def test_buscar_limite(texto, ahora, esperado):
    assert claude.buscar_limite(texto, ahora) == esperado


@pytest.mark.parametrize("uso,esperado", [
    ({"name": "Read", "input": {"file_path": "C:/x/trabajo/dibujos/hoja_2.jpg"}}, "Mirando hoja_2.jpg"),
    ({"name": "Read", "input": {"file_path": "guion.yaml"}}, "Leyendo guion.yaml"),
    ({"name": "Edit", "input": {"file_path": "/v/guion.yaml"}}, "Escribiendo guion.yaml"),
    ({"name": "WebSearch", "input": {"query": "sitio de Constantinopla"}}, "Buscando en internet: sitio de Constantinopla"),
    ({"name": "WebFetch", "input": {"url": "https://x"}}, "Leyendo una página de internet"),
])
def test_avance_de_cada_herramienta(uso, esperado):
    ev = {"type": "assistant", "message": {"content": [{"type": "tool_use", **uso}]}}
    assert claude.avance_de(ev) == esperado
    assert claude.avance_de({"type": "assistant", "message": {"content": [{"type": "text", "text": "hola"}]}}) is None


def test_correr_con_el_falso(tmp_path):
    reg, vistos = tmp_path / "r.jsonl", []
    r = claude.correr(CLAUDE_FALSO, tmp_path, claude.argumentos(tmp_path / "i.md", esquema={"type": "object"}),
                      "Encargo: tema\nÁrea: historia", reg, al_avance=vistos.append)
    assert r.sesion == "ses-1" and r.error is None and r.datos["tema"] == "La casa que apareció en el mapa"
    assert vistos and reg.read_text("utf-8").count("\n") >= 3


def test_correr_avisa_limite_y_sesion_perdida(tmp_path, monkeypatch):
    config_claude_falso(tmp_path, monkeypatch, limite="Claude AI usage limit reached|1797530400")
    with pytest.raises(claude.LimiteDeUso) as e:
        claude.correr(CLAUDE_FALSO, tmp_path, claude.argumentos(tmp_path / "i.md"), "Encargo: guion", tmp_path / "r")
    assert e.value.hasta == 1797530400.0
    config_claude_falso(tmp_path, monkeypatch)
    with pytest.raises(claude.SesionPerdida):   # «vieja» no la creó nadie
        claude.correr(CLAUDE_FALSO, tmp_path, claude.argumentos(tmp_path / "i.md", sesion="vieja"), "Encargo: guion", tmp_path / "r")


def test_guion_auto_sin_avisos(tmp_path):
    import shutil
    from app.guiones import analizar
    from conftest import cfg_de_prueba
    from motor import estilo
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", tmp_path / "guion.yaml")
    tema = {**estilo.leer_tema(estilo.buscar("fronteras", cfg_de_prueba(tmp_path))), "palabras_largo": [120, 160]}   # «muestra»
    a = analizar(tmp_path, tema)
    assert a["ok"] and a["avisos"] == [], a["avisos"]


def _hasta(c, cond, seg=15):
    """Pregunta cómo va el inicio de sesión (como hace la pantalla) hasta que se cumpla `cond`."""
    import time
    limite = time.time() + seg
    while not cond(e := c.get("/api/claude/iniciar-sesion").json()):
        assert time.time() < limite, e
        time.sleep(0.05)
    return e


def test_iniciar_sesion_muestra_el_enlace_y_queda_lista(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True)
    c = cliente_de_prueba(tmp_path)
    assert c.get("/api/claude/estado?fresco=1").json()["sesion"] is False
    assert c.get("/api/claude/iniciar-sesion").json() == {"estado": "nada", "url": None, "pide_codigo": False, "mensaje": None}
    assert c.post("/api/claude/iniciar-sesion").json()["estado"] == "esperando"
    e = _hasta(c, lambda e: e["url"])
    assert e["url"] == "https://claude.ai/oauth/authorize?code=falso"
    assert _hasta(c, lambda e: e["estado"] != "esperando")["estado"] == "listo"
    assert c.get("/api/claude/estado").json()["sesion"] is True   # sin esperar a que caduque lo recordado


def test_codigo_pegado_llega_a_claude(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    c = cliente_de_prueba(tmp_path)
    c.post("/api/claude/iniciar-sesion")
    _hasta(c, lambda e: e["pide_codigo"])   # la pregunta no termina en salto de línea
    assert c.post("/api/claude/codigo", json={"codigo": "  bien \n"}).status_code == 200
    assert _hasta(c, lambda e: e["estado"] != "esperando")["estado"] == "listo"


def test_codigo_malo_dice_que_no_se_pudo(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    c = cliente_de_prueba(tmp_path)
    c.post("/api/claude/iniciar-sesion")
    _hasta(c, lambda e: e["pide_codigo"])
    c.post("/api/claude/codigo", json={"codigo": "mal"})
    e = _hasta(c, lambda e: e["estado"] != "esperando")
    assert e["estado"] == "error" and e["mensaje"].startswith("No se pudo iniciar la sesión.") and "Invalid code" in e["mensaje"]
    assert c.post("/api/claude/iniciar-sesion").json()["estado"] == "esperando"   # se puede volver a intentar
    c.post("/api/claude/cancelar-sesion")


def test_pulsar_dos_veces_no_abre_dos_navegadores(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    c = cliente_de_prueba(tmp_path)
    c.post("/api/claude/iniciar-sesion"); _hasta(c, lambda e: e["pide_codigo"])
    c.post("/api/claude/iniciar-sesion")
    assert c.get("/api/claude/iniciar-sesion").json()["pide_codigo"] is True   # sigue el mismo
    c.post("/api/claude/cancelar-sesion")


def test_cancelar_o_salir_cierra_el_inicio_de_sesion(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    c = cliente_de_prueba(tmp_path)
    for cerrar in ("/api/claude/cancelar-sesion", "/api/salir"):
        c.post("/api/claude/iniciar-sesion"); _hasta(c, lambda e: e["pide_codigo"])
        proc = c.app.state.inicio_claude._proc
        assert c.post(cerrar).status_code == 200
        proc.wait(timeout=10)
        assert c.get("/api/claude/iniciar-sesion").json()["estado"] == "nada"
    assert c.post("/api/claude/codigo", json={"codigo": "bien"}).status_code == 409


def test_si_nadie_termina_se_cancela_solo(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    monkeypatch.setattr(claude.InicioSesion, "PLAZO_S", 1.0)
    c = cliente_de_prueba(tmp_path)
    c.post("/api/claude/iniciar-sesion")
    e = _hasta(c, lambda e: e["estado"] == "error")
    assert "Vuelve a darle a «Iniciar sesión»" in e["mensaje"]


def test_sin_claude_instalado_no_se_puede_iniciar(tmp_path, monkeypatch):
    from conftest import cliente_de_prueba
    monkeypatch.setattr(claude, "exe_claude", lambda: None)
    r = cliente_de_prueba(tmp_path).post("/api/claude/iniciar-sesion")
    assert r.status_code == 409 and r.json()["mensaje"] == claude.NO_INSTALADO


def test_no_abre_terminal(monkeypatch):
    import sys
    assert not hasattr(claude, "abrir_terminal")
    vistos = []

    def popen(orden, **k):
        vistos.append((orden, k))
        raise OSError("hasta aquí")
    monkeypatch.setattr(claude.subprocess, "Popen", popen)
    e = claude.InicioSesion().empezar(["claude"])
    assert e["estado"] == "error"
    orden, k = vistos[0]
    assert orden == ["claude", "auth", "login", "--claudeai"] and not k.get("shell")
    if sys.platform == "win32":
        assert k["creationflags"] & 0x08000000
