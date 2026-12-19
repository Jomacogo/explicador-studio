"""Panel del video con Claude: fases, Detener, Seguir con Claude y pausa por cuota."""
import re
import time

import pytest
from playwright.sync_api import expect

from interfaz.ayudas import espera

pytestmark = pytest.mark.interfaz
FASES = ["Tema", "Guion", "Dibujos", "Miniaturas", "Elegir", "Voz", "Revisar", "Montaje"]


def _lanzar(pagina):
    pagina.get_by_role("button", name="Aleatorio").click()
    pagina.get_by_label("Duración").select_option(label="Muestra (1 min)")
    pagina.get_by_role("button", name="Hacer el video con Claude").click()


def test_panel_muestra_fases_y_termina(pagina, app_viva):
    _lanzar(pagina)
    panel = pagina.get_by_role("region", name="Haciendo el video con Claude")
    espera(lambda: panel.is_visible())
    for f in FASES:
        assert panel.get_by_text(f, exact=True).count() == 1
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)
    pagina.get_by_role("link", name="Ver en la Biblioteca").click()
    expect(pagina).to_have_url(re.compile(r"#/biblioteca/[^/]+_"))


def test_detener_y_seguir_con_claude(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, pausa=20)
    _lanzar(pagina)
    espera(lambda: pagina.get_by_role("button", name="Detener").is_visible())
    espera(lambda: "Claude elige el tema" in pagina.get_by_role("region", name="Haciendo el video con Claude").inner_text())
    pagina.get_by_role("button", name="Detener").click()
    espera(lambda: pagina.get_by_role("button", name="Seguir con Claude").is_visible(), 10)
    config_claude_falso(tmp_path, monkeypatch)
    pagina.get_by_role("button", name="Seguir con Claude").click()
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)


def test_pausa_por_cuota_dice_la_hora(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    hasta = int(time.time()) + 3600
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{hasta}", limite_encargo="guion")
    _lanzar(pagina)
    hora = time.strftime("%H:%M", time.localtime(hasta + app_viva.cola.MARGEN_REANUDAR))   # cuándo sigue de verdad
    espera(lambda: pagina.get_by_text(f"Sigue sola a las {hora}").is_visible(), 30)
    assert pagina.get_by_role("button", name="Seguir con Claude").is_visible()
    assert pagina.get_by_text("Mientras tanto puedes seguir tú en cada paso.").is_visible()


def test_pausa_que_sigue_despues_de_cerrar_el_programa(pagina, app_viva):
    from app import automatico, proyectos
    pid = proyectos.nuevo(app_viva.cfg, "", "fronteras", aleatorio=True, duracion="muestra")
    automatico._guardar_claude(app_viva.cfg, pid, pausa_hasta=time.time() + 600)   # pausado y el programa se cerró
    pagina.goto(f"{app_viva.base}/#/crear/{pid}")
    espera(lambda: pagina.get_by_text("Prueba otra vez después de las").is_visible())
    pagina.get_by_role("button", name="Seguir con Claude").click()
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)


def test_mientras_corre_se_puede_mirar_otro_paso(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, pausa=4)
    _lanzar(pagina)
    espera(lambda: pagina.get_by_role("button", name="Detener").is_visible())
    pagina.get_by_role("link", name="Dibujos").click(timeout=30_000)   # el guion queda hecho mientras sigue el trabajo
    expect(pagina).to_have_url(re.compile(r"/dibujos$"))
    assert pagina.get_by_role("region", name="Haciendo el video con Claude").is_visible()
    assert pagina.get_by_role("button", name="Detener").is_visible()


def test_el_guion_que_escribe_claude_aparece_en_el_paso_guion(pagina, app_viva):
    _lanzar(pagina)
    expect(pagina).to_have_url(re.compile(r"/guion$"))
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)
    espera(lambda: "largo:" in pagina.get_by_label("Guion").input_value())


def test_lo_que_escribes_en_el_guion_no_se_pisa(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, pausa=3)
    _lanzar(pagina)
    expect(pagina).to_have_url(re.compile(r"/guion$"))
    pagina.get_by_label("Guion").fill("titulo: lo mío")
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)
    assert pagina.get_by_label("Guion").input_value() == "titulo: lo mío"


def test_video_a_medias_despues_de_cerrar_ofrece_seguir(pagina, app_viva):
    from app import proyectos
    pid = proyectos.nuevo(app_viva.cfg, "", "fronteras", aleatorio=True, duracion="muestra", shorts=1)
    pagina.goto(f"{app_viva.base}/#/crear/{pid}")                   # se fue la luz: ni trabajo ni pausa guardada
    panel = pagina.get_by_role("region", name="El video con Claude quedó a medias")
    espera(lambda: panel.is_visible())
    panel.get_by_role("button", name="Seguir con Claude").click()
    espera(lambda: pagina.get_by_text("Listo: el video ya está en la Biblioteca").is_visible(), 60)


def test_la_pausa_se_puede_detener(pagina, app_viva, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    hasta = int(time.time()) + 3600
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{hasta}", limite_encargo="guion")
    _lanzar(pagina)
    espera(lambda: pagina.get_by_text("Sigue sola a las").is_visible(), 30)
    pagina.get_by_role("button", name="Detener").click()
    espera(lambda: pagina.get_by_text("Detuviste el video con Claude").is_visible(), 10)
    assert not app_viva.cola._temporizadores
