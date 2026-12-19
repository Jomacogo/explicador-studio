"""Crear «Solo un short»: sin duración, sin miniatura y sin nada del largo, hasta la Biblioteca."""
import pytest
from playwright.sync_api import expect

from conftest import DATOS

pytestmark = pytest.mark.interfaz

YAML_SHORT = (DATOS / "guion_short" / "guion.yaml").read_text("utf-8")


def test_crear_solo_un_short(app_viva, pagina):
    expect(pagina.get_by_label("Un video largo")).to_be_checked()
    pagina.get_by_label("Solo un short").check()
    expect(pagina.get_by_label("Duración")).to_be_hidden(); expect(pagina.get_by_label("Shorts", exact=True)).to_be_hidden()
    pagina.get_by_label("Tema").fill("Una casa en el mapa"); pagina.get_by_role("button", name="Fronteras").click()
    pagina.get_by_role("button", name="Seguir con el guion").click()
    pagina.get_by_label("Guion").fill(YAML_SHORT); pagina.get_by_role("button", name="Revisar el guion").click()
    expect(pagina.get_by_text("short 1: 15 planos", exact=False)).to_be_visible(); expect(pagina.get_by_text("largo:", exact=False)).to_have_count(0)
    pagina.get_by_role("button", name="Hacer los dibujos").click()
    expect(pagina.get_by_role("img", name="casa vertical, semilla 11")).to_be_visible(timeout=20_000)
    expect(pagina.get_by_role("region", name="Avance del trabajo")).to_be_hidden(timeout=20_000)
    pagina.get_by_role("button", name="elegir el resto al azar").click()
    pagina.get_by_role("button", name="Seguir con la voz").click()
    pagina.get_by_role("button", name="Grabar la voz").click()
    pagina.get_by_role("button", name="Seguir con la revisión").click(timeout=20_000)
    pagina.get_by_role("button", name="Hacer las capturas").click()
    expect(pagina.get_by_role("img", name="short 1, plano 1, captura 1")).to_be_visible(timeout=20_000)
    pagina.get_by_role("navigation", name="Pasos").get_by_role("link", name="Listo").click()
    expect(pagina.get_by_text("Se monta el short", exact=False)).to_be_visible(); expect(pagina.get_by_text("Miniatura", exact=True)).to_have_count(0)
    pagina.get_by_role("button", name="Montar el video").click()
    pagina.get_by_role("link", name="Ver en la Biblioteca").click(timeout=20_000)
    expect(pagina.get_by_role("tab", name="Short 1")).to_be_visible(); expect(pagina.get_by_role("tab")).to_have_count(1)


def test_el_estimado_es_el_del_short(app_viva, pagina):
    antes = pagina.get_by_text("Tarda ", exact=False).inner_text()
    pagina.get_by_label("Solo un short").check()
    expect(pagina.get_by_text(antes, exact=True)).to_have_count(0)
    expect(pagina.get_by_text("Tarda ", exact=False)).to_be_visible()


def test_con_claude_un_short_no_lleva_la_fase_de_miniatura(app_viva, pagina, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, pausa=0.5)
    pagina.reload()
    pagina.get_by_label("Solo un short").check(); pagina.get_by_label("Tema").fill("Una casa")
    pagina.get_by_role("button", name="Hacer el video con Claude").click()
    fases = pagina.get_by_role("list").filter(has_text="Elegir")
    expect(fases.get_by_role("listitem")).to_have_count(7)
    expect(fases).not_to_contain_text("Miniaturas")
