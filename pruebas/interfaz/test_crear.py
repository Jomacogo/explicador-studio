"""Crear video: Tema, Guion y Dibujos."""
import json
import re

import pytest
from playwright.sync_api import expect

from app.proyectos import videos
from interfaz.ayudas import YAML_MINI, _nuevo

pytestmark = pytest.mark.interfaz


def test_tema_crea_el_proyecto(app_viva, pagina):
    _nuevo(pagina); expect(pagina).to_have_url(re.compile(r"#/crear/\d{4}-\d\d-\d\d_una-casa-en-el-mapa/guion$"))
    assert len(list(videos(app_viva.cfg).iterdir())) == 1


def test_la_pagina_no_pide_el_proyecto_sin_parar(app_viva, pagina):
    pedidos = []
    pagina.on("request", lambda r: re.search(r"/api/proyectos/[^/?]+$", r.url) and pedidos.append(r.url))
    _nuevo(pagina); expect(pagina.get_by_label("Guion")).to_be_visible()
    pagina.wait_for_timeout(1000); antes = len(pedidos); pagina.wait_for_timeout(2000)
    assert len(pedidos) - antes <= 1, f"{len(pedidos) - antes} pedidos del proyecto en 2 s sin hacer nada"


def test_sin_paso_en_la_direccion_el_paso_no_cambia_solo(app_viva, pagina):
    _nuevo(pagina); pagina.get_by_role("link", name="Nuevo video").click()
    pagina.get_by_role("link", name=re.compile("Una casa en el mapa")).click()  # «Seguir con…» lleva a #/crear/<id>
    pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    expect(pagina.get_by_text("largo: 3 planos")).to_be_visible()
    pagina.wait_for_timeout(1000)
    expect(pagina.get_by_text("largo: 3 planos")).to_be_visible(); expect(pagina).to_have_url(re.compile(r"/guion$"))


def test_lo_pegado_antes_de_que_cargue_el_guion_no_se_borra(app_viva, pagina):
    retenidos = []  # la carga del guion guardado tarda: se retiene hasta después de pegar
    pagina.route(re.compile(r"/api/proyectos/[^/]+/guion$"),
                 lambda r: retenidos.append(r) if r.request.method == "GET" else r.continue_())
    _nuevo(pagina); pagina.get_by_label("Guion").fill(YAML_MINI); pagina.wait_for_timeout(200)
    assert retenidos, "no se pidió el guion guardado"
    retenidos[0].continue_(); pagina.wait_for_timeout(500)
    expect(pagina.get_by_label("Guion")).to_have_value(YAML_MINI)


def test_guion_pegado_muestra_planos_y_errores(pagina):
    _nuevo(pagina)
    pagina.get_by_label("Guion").fill(YAML_MINI.replace("Tenía diez ventanas de madera.", "Tenía 10 ventanas."))
    pagina.get_by_role("button", name="Revisar el guion").click()
    expect(pagina.get_by_text("largo plano 2")).to_be_visible()
    pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    expect(pagina.get_by_text("largo: 3 planos")).to_be_visible()
    expect(pagina.get_by_text("Quedaba en el norte de Colombia.")).to_be_visible()


def test_usar_el_ejemplo_del_estilo(pagina):
    _nuevo(pagina); pagina.get_by_role("button", name="Usar el guion de ejemplo de Fronteras").click()
    expect(pagina.get_by_label("Guion")).to_have_value(re.compile("Constantinopla"))


def test_editar_el_texto_de_un_plano(app_viva, pagina):
    _nuevo(pagina); pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    pagina.get_by_text("Tenía diez ventanas de madera.").click()
    pagina.get_by_role("textbox", name="Texto del plano").fill("Tenía doce ventanas de roble."); pagina.keyboard.press("Enter")
    expect(pagina.get_by_text("Tenía doce ventanas de roble.")).to_be_visible()
    (c,) = videos(app_viva.cfg).iterdir(); assert "doce ventanas de roble" in (c / "guion.yaml").read_text("utf-8")


def test_hacer_y_elegir_dibujos(app_viva, pagina):
    _nuevo(pagina); pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    pagina.get_by_role("button", name="Hacer los dibujos").click()
    expect(pagina.get_by_role("img", name="casa, semilla 12")).to_be_visible(timeout=20_000)
    pagina.get_by_role("img", name="casa, semilla 12").click()
    pagina.get_by_role("button", name="elegir el resto al azar").click()
    expect(pagina.get_by_text("2 de 2 elegidos")).to_be_visible()
    (c,) = videos(app_viva.cfg).iterdir(); assert json.loads((c / "elegidos.json").read_text("utf-8"))["casa"] == 12
    pagina.get_by_role("button", name="↻ otros").first.click()
    expect(pagina.get_by_role("img", name="casa, semilla 14")).to_be_visible(timeout=20_000)
    expect(pagina.get_by_role("button", name="Seguir con la voz")).to_be_enabled()


def test_recargar_a_mitad_muestra_el_avance(app_viva, pagina, monkeypatch):
    monkeypatch.setenv("MOTOR_FALSO_PAUSA", "0.4")
    _nuevo(pagina); pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    pagina.get_by_role("button", name="Hacer los dibujos").click(); expect(pagina.get_by_text("Dibujando")).to_be_visible(timeout=30_000)
    pagina.reload(); expect(pagina.get_by_text("Dibujando")).to_be_visible()
    expect(pagina.get_by_role("img", name="casa, semilla 11")).to_be_visible(timeout=30_000)
