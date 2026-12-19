"""Crear video: Voz, Revisar, Listo, «Hacer todo sin parar» y el aviso al terminar."""
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from app.proyectos import videos
from interfaz.ayudas import YAML_MINI, _hasta_capturas, _hasta_dibujos_elegidos, _nuevo, espera

pytestmark = pytest.mark.interfaz


def test_voz_revisar_y_listo(app_viva, pagina):
    _hasta_dibujos_elegidos(pagina); pagina.get_by_role("button", name="Seguir con la voz").click()
    pagina.get_by_role("button", name="Grabar la voz").click()
    pagina.get_by_role("button", name="Seguir con la revisión").click(timeout=20_000)
    pagina.get_by_role("button", name="Hacer las capturas").click()
    expect(pagina.get_by_role("img", name="largo, plano 1, captura 1")).to_be_visible(timeout=20_000)
    pagina.get_by_role("button", name="Montar el video").click()
    expect(pagina.get_by_role("img", name="miniatura 2")).to_be_visible(timeout=20_000)
    (c,) = videos(app_viva.cfg).iterdir(); v2 = (c / "miniatura_v2.png").read_bytes()
    pagina.get_by_role("img", name="miniatura 2").click()
    espera(lambda: (c / "miniatura.png").read_bytes() == v2)
    pagina.get_by_role("link", name="Ver en la Biblioteca").click(); expect(pagina).to_have_url(re.compile(r"#/biblioteca/"))


def test_cambiar_texto_en_revisar_pide_capturas_nuevas(app_viva, pagina):
    _hasta_capturas(pagina)
    pagina.get_by_role("img", name="largo, plano 2, captura 1").click()
    pagina.get_by_role("textbox", name="Texto del plano").fill("Tenía doce ventanas de roble."); pagina.keyboard.press("Enter")
    expect(pagina.get_by_role("button", name="Volver a hacer las capturas")).to_be_visible()


def test_todo_sin_parar(app_viva, pagina):
    _nuevo(pagina); pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    pagina.get_by_label("Hacer todo sin parar").check(); pagina.get_by_role("button", name="Hacer todo sin parar").click()
    expect(pagina.get_by_role("link", name="Ver en la Biblioteca")).to_be_visible(timeout=30_000)
    (c,) = videos(app_viva.cfg).iterdir(); assert (c / "short1.mp4").exists() and (c / "paquete_largo.json").exists()


def test_error_con_mensaje_e_informe(app_viva, pagina):
    _hasta_dibujos_elegidos(pagina); (c,) = videos(app_viva.cfg).iterdir(); (c / "falla_voz").touch()
    pagina.get_by_role("button", name="Seguir con la voz").click(); pagina.get_by_role("button", name="Grabar la voz").click()
    expect(pagina.get_by_text("El motor de voz terminó con código 1")).to_be_visible(timeout=20_000)
    pagina.get_by_role("button", name="Copiar informe").click(); expect(pagina.get_by_role("button", name="Copiado ✓")).to_be_visible()
    texto = pagina.evaluate("navigator.clipboard.readText()")
    assert "Explicador Studio" in texto and str(Path.home()) not in texto


def test_copiar_informe_tras_reintentar_copia_el_del_ultimo_fallo(app_viva, pagina):
    _hasta_dibujos_elegidos(pagina); (c,) = videos(app_viva.cfg).iterdir(); (c / "falla_voz").write_text("Primer fallo de la voz", "utf-8")
    pagina.get_by_role("button", name="Seguir con la voz").click(); pagina.get_by_role("button", name="Grabar la voz").click()
    expect(pagina.get_by_text("Primer fallo de la voz")).to_be_visible(timeout=20_000)
    (c / "falla_voz").write_text("Segundo fallo de la voz", "utf-8"); pagina.get_by_role("button", name="Grabar la voz").click()
    expect(pagina.get_by_text("Segundo fallo de la voz")).to_be_visible(timeout=20_000)
    pagina.get_by_role("button", name="Copiar informe").click(); expect(pagina.get_by_role("button", name="Copiado ✓")).to_be_visible()
    texto = pagina.evaluate("navigator.clipboard.readText()")
    assert "Segundo fallo de la voz" in texto and "Primer fallo" not in texto


def test_doble_clic_en_una_miniatura_la_elige_una_vez(app_viva, pagina):
    _hasta_capturas(pagina); pagina.get_by_role("button", name="Montar el video").click()
    expect(pagina.get_by_role("img", name="miniatura 2")).to_be_visible(timeout=20_000)
    (c,) = videos(app_viva.cfg).iterdir(); v2 = (c / "miniatura_v2.png").read_bytes()
    pagina.get_by_role("img", name="miniatura 2").dblclick(); pagina.wait_for_timeout(1000)
    assert (c / "miniatura.png").read_bytes() == v2


def test_avisa_al_terminar(app_viva, pagina):
    pagina.add_init_script("""window.__avisos = []; window.Notification = class { constructor(t, o) { window.__avisos.push(o.body) }
                              static permission = 'granted'; static requestPermission() { return Promise.resolve('granted') } };
                              Object.defineProperty(document, 'visibilityState', {get: () => 'hidden'});""")
    pagina.reload(); _hasta_dibujos_elegidos(pagina)
    assert any("Terminó" in a for a in pagina.evaluate("window.__avisos"))
