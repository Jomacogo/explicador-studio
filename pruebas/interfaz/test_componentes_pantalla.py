"""Pantalla Componentes: el equipo, qué falta, instalar con avance y la sesión de Claude. Nada de terminales."""
import json
import re

import pytest
from playwright.sync_api import expect

from interfaz.ayudas import espera

pytestmark = pytest.mark.interfaz

NOMBRES = {"dibujos": ["ComfyUI", "flux-2-klein-4b-fp8.safetensors"], "voz": ["Qwen3-TTS-12Hz-1.7B-Base"], "montaje": ["ffmpeg"]}


@pytest.fixture
def estrenar(app_viva, tmp_path, monkeypatch):
    """Un PC recién instalado: falta todo y el instalador falso va dejando una marca por cada motor."""
    from app import componentes, servidor
    monkeypatch.setattr(componentes, "faltas", lambda cfg: {
        q: [] if (cfg.programa / f"puesto_{q}").exists() else n for q, n in NOMBRES.items()})
    monkeypatch.setattr(servidor, "motores_instalados", lambda cfg: {
        "imagen": (cfg.programa / "puesto_dibujos").exists(), "voz": (cfg.programa / "puesto_voz").exists(),
        "ffmpeg": (cfg.programa / "puesto_montaje").exists(), "chromium": True})

    def conf(**d):
        (tmp_path / "inst.json").write_text(json.dumps({"deja": {q: [f"puesto_{q}"] for q in NOMBRES}, **d}), "utf-8")
        monkeypatch.setenv("INSTALADOR_FALSO", str(tmp_path / "inst.json"))
    conf()
    return conf


def motor(pagina, nombre):
    return pagina.get_by_role("region", name=nombre, exact=True)


def test_primera_vez_lleva_a_componentes(app_viva, estrenar, pagina):
    pagina.goto(app_viva.url)
    expect(pagina).to_have_url(re.compile(r"#/componentes$"))
    pagina.get_by_role("link", name="Biblioteca").click()   # pero no obliga a quedarse
    expect(pagina).to_have_url(re.compile(r"#/biblioteca$"))


def test_con_todo_instalado_abre_en_crear(pagina):
    expect(pagina.get_by_role("heading", name="¿De qué es el video?")).to_be_visible()
    assert "componentes" not in pagina.url


def test_muestra_tarjeta_y_recomendacion(app_viva, estrenar, pagina):
    pagina.goto(app_viva.base + "/#/componentes")
    equipo = pagina.get_by_role("region", name="Tu equipo")
    expect(equipo.get_by_text("NVIDIA GeForce RTX 4060 Ti")).to_be_visible()
    expect(equipo.get_by_text("8 GB", exact=False).first).to_be_visible()
    expect(equipo.get_by_text("Completa", exact=True)).to_be_visible()
    expect(equipo.get_by_text("estimado", exact=False).first).to_be_visible()


def test_instalar_muestra_avance_y_queda_listo(app_viva, estrenar, pagina):
    estrenar(espera=0.4)
    pagina.goto(app_viva.base + "/#/componentes")
    pagina.get_by_role("button", name="Instalar lo que falta").click()
    expect(pagina.get_by_role("progressbar").first).to_be_visible()
    expect(pagina.get_by_text("Bajando", exact=False).first).to_be_visible()
    for m in ("Herramientas del montaje", "Dibujos", "Voz"):
        expect(motor(pagina, m).get_by_text("Listo", exact=True)).to_be_visible(timeout=20_000)
    expect(pagina.get_by_role("button", name="Instalar lo que falta")).to_be_hidden()
    pagina.get_by_role("link", name="Crear video").click()
    expect(pagina.get_by_text("Falta instalar")).to_be_hidden()   # sin recargar la página


def test_se_puede_cancelar_y_volver_a_instalar(app_viva, estrenar, pagina):
    estrenar(espera=5)
    pagina.goto(app_viva.base + "/#/componentes")
    motor(pagina, "Voz").get_by_role("button", name="Instalar", exact=True).click()
    motor(pagina, "Voz").get_by_role("button", name="Cancelar").click()
    expect(motor(pagina, "Voz").get_by_role("button", name="Instalar", exact=True)).to_be_enabled()


def test_si_falla_dice_por_que_y_deja_reintentar(app_viva, estrenar, pagina):
    estrenar(falla={"voz": "Se cortó la conexión. Vuelve a darle a Instalar: sigue donde quedó."})
    pagina.goto(app_viva.base + "/#/componentes")
    motor(pagina, "Voz").get_by_role("button", name="Instalar", exact=True).click()
    expect(motor(pagina, "Voz").get_by_text("Se cortó la conexión.", exact=False)).to_be_visible()
    estrenar()
    motor(pagina, "Voz").get_by_role("button", name="Instalar", exact=True).click()
    expect(motor(pagina, "Voz").get_by_text("Listo", exact=True)).to_be_visible(timeout=15_000)


def test_ya_tengo_los_modelos_con_carpeta_vacia_lo_dice(app_viva, estrenar, pagina, tmp_path, monkeypatch):
    from app import componentes
    (tmp_path / "vacía ñ").mkdir()
    monkeypatch.setattr(componentes, "elegir_carpeta", lambda: str(tmp_path / "vacía ñ"))
    pagina.goto(app_viva.base + "/#/componentes")
    d = motor(pagina, "Dibujos")
    d.get_by_role("button", name="Ya tengo los modelos").click()
    d.get_by_role("button", name="Buscar…").click()
    expect(d.get_by_label("Carpeta de los modelos")).to_have_value(str(tmp_path / "vacía ñ"))
    d.get_by_role("button", name="Usar esta carpeta").click()
    expect(d.get_by_text("En esa carpeta no están: flux-2-klein-4b-fp8.safetensors", exact=False)).to_be_visible()
    assert not app_viva.cola._todos


def test_equipo_que_no_puede_lo_dice_y_no_ofrece_bajar(app_viva, estrenar, pagina, monkeypatch):
    from app import componentes
    from app.equipo import Equipo, Tarjeta
    app_viva.app.state.equipo = Equipo("Windows 10", False, 16384, 200_000,
                                       [Tarjeta("nvidia", "NVIDIA GeForce GTX 1060", 6144, "560", 6.1, False)])
    pagina.goto(app_viva.base + "/#/componentes")
    expect(pagina.get_by_text("Todavía no se puede en este equipo.", exact=False)).to_be_visible()
    expect(motor(pagina, "Dibujos").get_by_role("button", name="Instalar", exact=True)).to_be_hidden()
    expect(pagina.get_by_role("button", name="Instalar lo que falta")).to_be_hidden()


def test_iniciar_sesion_claude_con_codigo(app_viva, pagina, tmp_path, monkeypatch):
    from conftest import config_claude_falso
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True, pide_codigo=True)
    pagina.goto(app_viva.base + "/#/componentes")
    c = motor(pagina, "Claude")
    c.get_by_role("button", name="Iniciar sesión en Claude").click()
    expect(c.get_by_role("link", name="Abrir la página de Claude")).to_be_visible()
    c.get_by_label("Pega aquí el código").fill("bien")
    c.get_by_role("button", name="Enviar código").click()
    expect(c.get_by_text("Sesión iniciada", exact=False)).to_be_visible(timeout=15_000)


def test_claude_que_falta_se_instala_desde_aqui(app_viva, pagina, monkeypatch):
    from app import claude
    monkeypatch.setattr(claude, "exe_claude", lambda: None)
    pagina.goto(app_viva.base + "/#/componentes")
    c = motor(pagina, "Claude")
    expect(c.get_by_text("plan de Claude", exact=False)).to_be_visible()
    c.get_by_role("button", name="Instalar Claude Code").click()
    espera(lambda: [t.opciones.get("que") for t in app_viva.cola._todos] == ["claude"])


def test_no_hay_ordenes_de_terminal(app_viva, estrenar, pagina):
    for ruta in ("componentes", "crear", "ajustes"):
        pagina.goto(f"{app_viva.base}/#/{ruta}"); pagina.wait_for_load_state("networkidle")
        for orden in ("python -m", "uv run", "playwright install"):
            assert orden not in pagina.content(), (ruta, orden)


@pytest.mark.parametrize("ancho", [1280, 900, 420])
def test_nada_se_sale_de_la_pantalla(app_viva, estrenar, pagina, ancho):
    pagina.set_viewport_size({"width": ancho, "height": 800})
    for ruta in ("componentes", "ajustes"):
        pagina.goto(f"{app_viva.base}/#/{ruta}"); pagina.wait_for_load_state("networkidle")
        sobra = pagina.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
        assert sobra <= 0, (ruta, ancho, sobra)
