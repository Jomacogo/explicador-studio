"""Biblioteca: tarjetas, filtros, reproductor, botones para abrir y copiar para YouTube."""
import json
import re

import pytest
from PIL import Image
from playwright.sync_api import expect

from app.proyectos import videos

pytestmark = pytest.mark.interfaz


@pytest.fixture
def pagina_biblioteca(app_viva, pagina, monkeypatch):
    """«listo» (largo + 1 short, miniatura y paquetes) y «legado» (solo shorts y guion.json, como las del Plan 1)."""
    from app import biblioteca
    monkeypatch.setattr(biblioteca, "_ffprobe", lambda *a, **k: 61.0)
    v = videos(app_viva.cfg)
    listo = v / "listo"; listo.mkdir(parents=True)
    for n in ("Casa.mp4", "short1.mp4"):
        (listo / n).write_bytes(b"x")
    Image.new("RGB", (64, 36), "teal").save(listo / "miniatura.png")
    (listo / "paquete_largo.json").write_text(json.dumps({"titulo": "Casa", "descripcion": "Una casa en el mapa.\n0:00 Inicio",
                                                          "etiquetas": ["casa", "mapa"]}), "utf-8")
    (listo / "paquete_short1.json").write_text(json.dumps({"titulo": "Casa corta", "descripcion": "#shorts",
                                                           "etiquetas": ["casa"]}), "utf-8")
    legado = v / "legado"; legado.mkdir()
    (legado / "guion.json").write_text(json.dumps({"titulo": "Cortés"}), "utf-8")
    for n in ("short1.mp4", "short2.mp4"):
        (legado / n).write_bytes(b"x")
    pagina.goto(app_viva.base + "/#/biblioteca")
    return pagina


def test_tarjetas_y_filtros(pagina_biblioteca):
    p = pagina_biblioteca
    expect(p.get_by_text("Largo · 1:01")).to_be_visible(); expect(p.get_by_text("+ 1 short")).to_be_visible()
    p.get_by_role("button", name="Shorts").click()
    expect(p.get_by_role("link", name=re.compile("Casa"))).to_have_count(0); expect(p.get_by_role("link", name=re.compile("Cortés"))).to_be_visible()


def test_detalle_reproductor_y_botones(app_viva, pagina_biblioteca):
    p = pagina_biblioteca; p.get_by_role("link", name=re.compile("Casa")).click()
    expect(p.locator("video")).to_have_attribute("src", re.compile(r"/api/proyectos/listo/archivo/Casa\.mp4$"))
    p.get_by_role("tab", name="Short 1").click()
    expect(p.locator("video")).to_have_attribute("src", re.compile(r"short1\.mp4$"))
    p.get_by_role("button", name="Abrir el video").click(); p.get_by_role("button", name="Su carpeta").click()
    from interfaz.ayudas import espera
    espera(lambda: len(app_viva.abiertos) >= 2)
    assert app_viva.abiertos[-2:] == [videos(app_viva.cfg) / "listo" / "short1.mp4", videos(app_viva.cfg) / "listo"]


def test_copiar_titulo(pagina_biblioteca):
    p = pagina_biblioteca; p.get_by_role("link", name=re.compile("Casa")).click()
    p.get_by_role("button", name="copiar").first.click()
    assert p.evaluate("navigator.clipboard.readText()") == "Casa"


def test_abrir_carpeta_de_videos(app_viva, pagina_biblioteca):
    pagina_biblioteca.get_by_role("button", name="Abrir la carpeta de videos").click()
    from interfaz.ayudas import espera
    espera(lambda: len(app_viva.abiertos) >= 1)
    assert app_viva.abiertos[-1] == videos(app_viva.cfg)


def test_se_actualiza_sola(app_viva, pagina_biblioteca):
    c = videos(app_viva.cfg) / "nuevo"; c.mkdir(); (c / "Tulipanes.mp4").write_bytes(b"x")
    pagina_biblioteca.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(pagina_biblioteca.get_by_role("link", name=re.compile("Tulipanes"))).to_be_visible()


# --- sacar shorts --------------------------------------------------------------------------------

def _terminado(app_viva, tipo="largo") -> str:
    """Un video de verdad (con el motor falso), terminado y con sus capturas."""
    import shutil

    from app import proyectos
    from conftest import DATOS, esperar
    pid = proyectos.nuevo(app_viva.cfg, "Una casa", "fronteras", tipo=tipo)
    shutil.copy(DATOS / ("guion_auto" if tipo == "largo" else "guion_short") / "guion.yaml",
                proyectos.carpeta(app_viva.cfg, pid) / "guion.yaml")
    for t in ("todo", "revisar"):
        assert esperar(app_viva.cola.agregar(pid, t), 60).estado == "hecho"
    return pid


def test_sacar_shorts_desde_la_biblioteca(app_viva, pagina):
    pid = _terminado(app_viva)
    pagina.goto(f"{app_viva.base}/#/biblioteca/{pid}")
    expect(pagina.get_by_role("tab")).to_have_count(3)   # largo, short 1 y miniatura
    caja = pagina.get_by_role("region", name="Sacar shorts")
    expect(caja.get_by_text("Tarda unos", exact=False)).to_be_visible()
    caja.get_by_label("Cuántos").select_option("2")
    caja.get_by_role("button", name="Sacar shorts").click()
    expect(caja.get_by_role("region", name="Avance del trabajo")).to_be_visible()
    expect(pagina.get_by_role("tab", name="Short 3")).to_be_visible(timeout=60_000)
    expect(caja.get_by_text("2 shorts nuevos")).to_be_visible()
    assert app_viva.cola._todos[-1].opciones["cuantos"] == 2
    expect(pagina.get_by_text("Cambia {LARGO} por el enlace", exact=False).first).to_be_visible()


def test_sacar_shorts_dice_por_que_no_pudo(app_viva, pagina, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, sacar_nada=True)
    pid = _terminado(app_viva)
    pagina.goto(f"{app_viva.base}/#/biblioteca/{pid}")
    caja = pagina.get_by_role("region", name="Sacar shorts")
    caja.get_by_role("button", name="Sacar shorts").click()
    expect(caja.get_by_text("Claude no escribió ningún short nuevo. Prueba otra vez.")).to_be_visible(timeout=30_000)
    expect(caja.get_by_role("button", name="Sacar shorts")).to_be_enabled()


def test_short_solo_no_ofrece_sacar_shorts(app_viva, pagina):
    pid = _terminado(app_viva, "short")
    pagina.goto(f"{app_viva.base}/#/biblioteca/{pid}")
    expect(pagina.get_by_role("tab", name="Short 1")).to_be_visible()
    expect(pagina.get_by_role("region", name="Sacar shorts")).to_have_count(0)


def test_shorts_a_medias_llevan_a_crear(app_viva, pagina, tmp_path, monkeypatch):
    import time

    from conftest import config_claude_falso, esperar
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{int(time.time()) + 3600}",
                        limite_encargo="elegir_dibujos")
    pid = _terminado(app_viva)
    assert esperar(app_viva.cola.agregar(pid, "sacar_shorts", {"cuantos": 1}), 60).estado == "pausado"
    pagina.goto(f"{app_viva.base}/#/biblioteca/{pid}")
    caja = pagina.get_by_role("region", name="Sacar shorts")
    caja.get_by_role("link", name="Terminarlos en Crear video").click()
    panel = pagina.get_by_role("region", name="Los shorts nuevos están en pausa")
    expect(panel.get_by_role("button", name="Seguir con Claude")).to_be_visible()
