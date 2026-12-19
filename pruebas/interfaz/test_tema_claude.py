"""Pantalla Tema: Aleatorio, opciones del video y «Hacer el video con Claude»."""
import re

import pytest
from playwright.sync_api import expect

from interfaz.ayudas import espera

pytestmark = pytest.mark.interfaz


def test_aleatorio_lanza_el_video_con_claude(pagina, app_viva):
    pagina.get_by_role("button", name="Aleatorio").click()
    assert pagina.get_by_role("button", name="Aleatorio").get_attribute("aria-pressed") == "true"
    assert pagina.get_by_label("Tema").is_disabled() and pagina.get_by_label("Tema").input_value() == "Claude elige el tema"
    pagina.get_by_label("¿De qué trata tu canal?").fill("historia y mitos")
    pagina.get_by_label("Duración").select_option(label="Muestra (1 min)")
    pagina.get_by_label("Shorts").select_option("1")
    espera(lambda: "cuota de tu plan de Claude" in pagina.get_by_text("Tarda un").inner_text())
    caja = pagina.get_by_role("region", name="Hacer el video con Claude")
    assert caja.get_by_text("Usan internet Claude, con tu cuenta, y las fotos de archivo de Wikimedia Commons.").is_visible()
    pagina.get_by_role("button", name="Hacer el video con Claude").click()
    expect(pagina).to_have_url(re.compile(r"#/crear/[^/]+_al-azar"))
    espera(lambda: any(t.tipo == "auto" for t in app_viva.cola._todos))
    from app import ajustes
    assert ajustes.leer(app_viva.cfg) == {"area_canal": "historia y mitos", "duracion": "muestra", "shorts": 1}


def test_lo_elegido_se_recuerda_la_proxima_vez(pagina, app_viva):
    from app import ajustes
    ajustes.guardar(app_viva.cfg, area_canal="ciencia para niños", duracion="corto", shorts=0)
    pagina.reload()
    espera(lambda: pagina.get_by_label("¿De qué trata tu canal?").input_value() == "ciencia para niños")
    assert pagina.get_by_label("Duración").input_value() == "corto" and pagina.get_by_label("Shorts").input_value() == "0"


def test_sin_sesion_de_claude_se_entra_desde_aqui(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    pagina.reload()
    espera(lambda: pagina.get_by_text("Claude Code no tiene la sesión iniciada.").is_visible())
    assert pagina.get_by_role("button", name="Hacer el video con Claude").is_disabled()
    pagina.get_by_role("button", name="Iniciar sesión en Claude").click()
    expect(pagina.get_by_text("Se abrió tu navegador para entrar con tu cuenta de Claude")).to_be_visible()
    expect(pagina.get_by_role("link", name="Abrir la página de Claude")).to_have_attribute(
        "href", "https://claude.ai/oauth/authorize?code=falso")
    pagina.get_by_label("Pega aquí el código").fill("bien")
    pagina.get_by_label("Pega aquí el código").press("Enter")   # no manda el formulario del video
    expect(pagina.get_by_role("button", name="Hacer el video con Claude")).to_be_enabled(timeout=15000)
    assert not app_viva.cola._todos


def test_codigo_malo_se_puede_volver_a_intentar(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    pagina.reload()
    pagina.get_by_role("button", name="Iniciar sesión en Claude").click()
    pagina.get_by_label("Pega aquí el código").fill("mal")
    pagina.get_by_role("button", name="Enviar código").click()
    expect(pagina.get_by_text("No se pudo iniciar la sesión.")).to_be_visible()
    expect(pagina.get_by_role("button", name="Iniciar sesión en Claude")).to_be_enabled()


def test_sin_tema_ni_aleatorio_lo_dice(pagina, app_viva):
    pagina.get_by_role("button", name="Hacer el video con Claude").click()
    espera(lambda: pagina.get_by_role("alert").is_visible())
    assert "Aleatorio" in pagina.get_by_role("alert").inner_text() and not app_viva.cola._todos


def test_el_camino_a_mano_sigue_igual(pagina, app_viva):
    pagina.get_by_label("Tema").fill("Una casa en el mapa")
    pagina.get_by_role("button", name="Seguir con el guion →").click()
    expect(pagina).to_have_url(re.compile(r"/guion$"))
    assert not any(t.tipo == "auto" for t in app_viva.cola._todos)
