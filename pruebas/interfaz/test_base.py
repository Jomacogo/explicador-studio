"""Base de las pantallas: menú, pie, aviso de motores, nada de Internet y Salir."""
import re

import pytest
from playwright.sync_api import expect

from conftest import proyecto_mini

pytestmark = pytest.mark.interfaz


def test_abre_con_menu_y_pie(pagina):
    expect(pagina.get_by_role("link", name="Crear video")).to_be_visible()
    expect(pagina.get_by_role("link", name="Biblioteca")).to_be_visible()
    menu = pagina.get_by_role("navigation", name="Menú").get_by_role("listitem").all_inner_texts()
    assert menu == ["Crear video", "Biblioteca", "Componentes", "Ajustes"]
    expect(pagina.get_by_text("Todo corre en tu PC. Solo usan internet Claude, con tu cuenta, y las fotos de archivo de Wikimedia Commons.")).to_be_visible()


def test_navega_a_biblioteca(pagina):
    pagina.get_by_role("link", name="Biblioteca").click()
    expect(pagina).to_have_url(re.compile(r"#/biblioteca$")); expect(pagina.get_by_role("heading", name="Mis videos")).to_be_visible()


def test_aviso_si_falta_un_motor(app_viva, pagina, monkeypatch):
    monkeypatch.setattr("app.servidor.motores_instalados", lambda cfg: {"imagen": False, "voz": True, "ffmpeg": True, "chromium": True})
    pagina.goto(app_viva.base + "/#/crear"); pagina.reload()
    aviso = pagina.get_by_text("Falta instalar el motor de dibujo.")
    expect(aviso).to_be_visible()
    aviso.get_by_role("link", name="Ve a Componentes").click()
    expect(pagina).to_have_url(re.compile(r"#/componentes$"))


def test_no_pide_nada_a_internet(app_viva, pagina):
    pedidas = []; pagina.on("request", lambda r: pedidas.append(r.url)); pagina.reload(); pagina.wait_for_load_state("networkidle")
    assert pedidas and all(u.startswith(app_viva.url.split("/?")[0]) for u in pedidas)


def test_salir_con_trabajo_pide_confirmar(app_viva, pagina, monkeypatch):
    monkeypatch.setenv("MOTOR_FALSO_PAUSA", "0.5"); app_viva.cola.agregar(proyecto_mini(app_viva.cfg), "voz")
    pagina.get_by_role("button", name="Salir").click()
    expect(pagina.get_by_text("Hay un trabajo en marcha")).to_be_visible()
