"""Pantalla Ajustes: voz, calidad de los dibujos, lo de cada video nuevo, fotos, acerca de y desinstalar."""

import pytest
from playwright.sync_api import expect

from conftest import proyecto_mini
from interfaz.ayudas import espera
from motor.config import cargar

pytestmark = pytest.mark.interfaz

CON_FOTOS = "Todo corre en tu PC. Solo usan internet Claude, con tu cuenta, y las fotos de archivo de Wikimedia Commons."
SIN_FOTOS = "Todo corre en tu PC. Solo usa internet Claude, con tu cuenta."


@pytest.fixture
def ajustes(app_viva, pagina):
    pagina.goto(app_viva.base + "/#/ajustes")
    expect(pagina.get_by_role("heading", name="Ajustes", exact=True)).to_be_visible()
    return pagina


def test_cambiar_voz_se_guarda(app_viva, ajustes):
    expect(ajustes.get_by_label("Grande")).to_be_checked()
    ajustes.get_by_label("Pequeña").check()
    espera(lambda: cargar(app_viva.cfg.datos).voz_modelo == "pequena")
    ajustes.reload()
    expect(ajustes.get_by_label("Pequeña")).to_be_checked()


def test_calidad_recomendada_y_la_que_no_esta_se_instala_ahi(app_viva, ajustes, monkeypatch):
    from app import componentes
    dibujos = ajustes.get_by_role("group", name="Calidad de los dibujos")
    expect(dibujos.get_by_text("recomendada", exact=False)).to_have_count(1)
    monkeypatch.setattr(componentes, "faltas", lambda cfg: {
        "dibujos": ["x.gguf"] if cfg.dibujos_calidad == "media" else [], "voz": [], "montaje": []})
    dibujos.get_by_label("Media").check()
    dibujos.get_by_role("button", name="Instalar").click()
    espera(lambda: [t.opciones.get("que") for t in app_viva.cola._todos] == ["dibujos"])


def test_creditos_visibles(app_viva, ajustes):
    from app import VERSION
    expect(ajustes.get_by_text("Hecho por José M. Correa (Jomacogo)")).to_be_visible()
    expect(ajustes.get_by_text(VERSION, exact=False)).to_be_visible(); expect(ajustes.get_by_text("licencia MIT", exact=False)).to_be_visible()
    ajustes.get_by_role("button", name="Ver el código en GitHub").click()
    espera(lambda: app_viva.abiertos == ["https://github.com/Jomacogo/explicador-studio"])   # con el navegador de siempre


def test_con_trabajo_en_marcha_lo_explica(app_viva, ajustes, monkeypatch):
    monkeypatch.setenv("MOTOR_FALSO_PAUSA", "1")
    app_viva.cola.agregar(proyecto_mini(app_viva.cfg), "voz")
    voz = ajustes.get_by_role("group", name="Voz")
    voz.get_by_label("Pequeña").click()
    expect(voz.get_by_text("Espera a que termine el trabajo en marcha para cambiar la voz o los dibujos.")).to_be_visible()
    expect(voz.get_by_label("Grande")).to_be_checked()   # la marca vuelve a lo que de verdad está puesto


def test_lo_de_cada_video_nuevo(app_viva, ajustes):
    from app import ajustes as aj
    ajustes.get_by_label("¿De qué trata tu canal?").fill("ciencia para niños"); ajustes.get_by_label("¿De qué trata tu canal?").press("Tab")
    ajustes.get_by_label("Duración").select_option("corto"); ajustes.get_by_label("Shorts").select_option("1")
    espera(lambda: aj.leer(app_viva.cfg) == {"area_canal": "ciencia para niños", "duracion": "corto", "shorts": 1})


def test_apagar_fotos_cambia_el_pie(app_viva, ajustes):
    expect(ajustes.get_by_text(CON_FOTOS)).to_be_visible()
    ajustes.get_by_label("Usar fotos de archivo").uncheck()
    expect(ajustes.get_by_text(SIN_FOTOS)).to_be_visible()
    assert app_viva.cfg.fotos_archivo is False
    ajustes.get_by_role("link", name="Crear video").click()
    expect(ajustes.get_by_text("Commons", exact=False)).to_have_count(0)


def test_abrir_la_carpeta_de_los_videos(app_viva, ajustes):
    expect(ajustes.get_by_text(str(app_viva.cfg.datos / "videos"))).to_be_visible()
    ajustes.get_by_role("button", name="Abrir la carpeta").click()
    espera(lambda: [str(x) for x in app_viva.abiertos] == [str(app_viva.cfg.datos / "videos")])


def test_avisa_si_no_alcanza_la_memoria(app_viva, ajustes):
    from app.equipo import Equipo, Tarjeta
    app_viva.app.state.equipo = Equipo("Windows 11", True, 16384, 200_000, [Tarjeta("nvidia", "NVIDIA GeForce RTX 3050", 6144, "560", 8.6, False)])
    ajustes.reload()
    ajustes.get_by_role("group", name="Calidad de los dibujos").get_by_label("Completa").check()
    expect(ajustes.get_by_text("Tu tarjeta tiene 6 GB", exact=False)).to_be_visible()


def test_desinstalar_pide_confirmar(app_viva, ajustes, monkeypatch):
    from app import desinstalar
    (app_viva.cfg.programa / "programa").mkdir(parents=True); (app_viva.cfg.programa / "programa" / ".instalado").write_text("")
    lanzados = []
    monkeypatch.setattr(desinstalar, "lanzar", lanzados.append)
    app_viva.app.state.cerrar = lambda: None   # el servidor de la prueba sigue vivo
    ajustes.reload()
    ajustes.get_by_role("button", name="Desinstalar…").click()
    d = ajustes.get_by_role("alertdialog")
    expect(d.get_by_text(str(app_viva.cfg.programa), exact=True)).to_be_visible(); expect(d.get_by_text(str(app_viva.cfg.datos), exact=True)).to_be_visible()
    d.get_by_role("button", name="Cancelar").click()
    expect(d).to_be_hidden(); assert lanzados == []
    ajustes.get_by_role("button", name="Desinstalar…").click()
    ajustes.get_by_role("alertdialog").get_by_role("button", name="Desinstalar").click()
    expect(ajustes.get_by_text("Se está desinstalando. Cierra esta ventana para que termine.")).to_be_visible()
    assert len(lanzados) == 1


def test_una_copia_del_codigo_explica_por_que_no_se_desinstala(ajustes):
    expect(ajustes.get_by_text("Esta copia no la puso el instalador", exact=False)).to_be_visible()
    expect(ajustes.get_by_role("button", name="Desinstalar…")).to_have_count(0)
