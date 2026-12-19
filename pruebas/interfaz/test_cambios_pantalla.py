"""«Lo que hizo Claude», pedirle cambios y la marca «Claude» en Dibujos."""
import re

import pytest
from playwright.sync_api import expect

from interfaz.ayudas import espera

pytestmark = pytest.mark.interfaz


def _video_hecho(pagina, app_viva):
    pagina.get_by_role("button", name="Aleatorio").click()
    pagina.get_by_label("Duración").select_option(label="Muestra (1 min)")
    pagina.get_by_role("button", name="Hacer el video con Claude").click()
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)


def test_dibujos_muestran_lo_que_hizo_claude_y_su_marca(pagina, app_viva):
    _video_hecho(pagina, app_viva)
    pagina.get_by_role("link", name="Dibujos").click()
    expect(pagina).to_have_url(re.compile(r"/dibujos$"))         # la caja del paso Guion también dice «Lo que hizo Claude»
    espera(lambda: pagina.get_by_text("Me quedo con la").first.is_visible())
    assert pagina.get_by_text("Lo que hizo Claude").is_visible()
    espera(lambda: pagina.get_by_label("Elegido por Claude").count() >= 1)


def test_guion_cuenta_el_tema_que_eligio(pagina, app_viva):
    _video_hecho(pagina, app_viva)
    espera(lambda: pagina.get_by_text("Lo que hizo Claude").is_visible())
    assert pagina.get_by_text("Nadie sabe quién la dibujó.", exact=False).is_visible()


def test_pedir_un_cambio_en_un_plano_y_rehacer(pagina, app_viva):
    _video_hecho(pagina, app_viva)
    pagina.get_by_role("link", name="Revisar").click()
    pagina.get_by_role("button", name="largo, plano 3, captura 1").click()
    panel = pagina.get_by_role("complementary", name=re.compile("Plano 3"))
    panel.get_by_label("Pedirle un cambio a Claude").fill("Que diga que la casa era roja.")
    panel.get_by_role("button", name="Pedirle a Claude").click()
    espera(lambda: pagina.get_by_text("Claude cambió: Cambié el plano 3.").is_visible(), 30)
    pagina.get_by_role("button", name="Rehacer lo que cambió").first.click()
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)
    assert [t.tipo for t in app_viva.cola._todos][-2:] == ["cambio", "auto"]


def test_pedir_un_cambio_general_desde_listo(pagina, app_viva):
    _video_hecho(pagina, app_viva)
    pagina.get_by_role("link", name="Listo").click()
    expect(pagina).to_have_url(re.compile(r"/listo$"))
    expect(pagina.get_by_role("heading", name="Montar el video")).to_be_visible()   # el paso Guion tiene la misma caja
    pagina.get_by_label("Pedirle un cambio a Claude").fill("Que diga que una casa salió en el mapa.")   # sin plano: el falso cambia el 1, que lleva «@una casa»
    pagina.get_by_role("button", name="Pedirle a Claude").click()
    espera(lambda: pagina.get_by_text("Claude cambió:").is_visible(), 30)
    espera(lambda: pagina.get_by_text("Lo que hizo Claude").is_visible())


def test_sin_claude_la_caja_esta_apagada(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    _video_hecho(pagina, app_viva)
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True)
    from app import claude
    claude._CACHE.clear()          # como si hubiera pasado más de un minuto desde la última vez que se preguntó
    pagina.get_by_role("link", name="Listo").click()
    espera(lambda: pagina.get_by_text("Claude Code no tiene la sesión iniciada.").is_visible())
    assert pagina.get_by_label("Pedirle un cambio a Claude").is_disabled()


def test_lo_elegido_a_mano_pierde_la_marca(pagina, app_viva):
    _video_hecho(pagina, app_viva)
    pagina.get_by_role("link", name="Dibujos").click()
    expect(pagina).to_have_url(re.compile(r"/dibujos$"))
    espera(lambda: pagina.get_by_label("Elegido por Claude").count() > 0)
    marcas = pagina.get_by_label("Elegido por Claude").count()
    pagina.get_by_role("button", name=re.compile(r"semilla \d+"), pressed=False).first.click()
    espera(lambda: pagina.get_by_label("Elegido por Claude").count() == marcas - 1)
