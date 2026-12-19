import json

import cv2
import pytest

from motor.estilo import REPO_ESTILOS, leer_tema
from motor.montaje.render import FaltaComponente, datos, hoja, video


def _pal(texto, s, e):
    ws = texto.split(); paso = (e - s) / len(ws)
    return [{"w": w, "s": round(s + k * paso, 3), "e": round(s + (k + 0.8) * paso, 3)} for k, w in enumerate(ws)]


@pytest.fixture
def montaje(tmp_path):
    planos = [
        {"t": "Una casa pequeña.", "plano": "libre", "titulo": "UNA *CASA* @casa", "fondo": "beige", "s": 0.0, "e": 0.5,
         "palabras": _pal("Una casa pequeña.", 0.0, 0.5), "_usa": [], "_dibujos": []},
        {"t": "Tenía cien ventanas.", "plano": "cuenta", "a": 100, "fondo": "azul", "s": 0.5, "e": 1.0,
         "palabras": _pal("Tenía cien ventanas.", 0.5, 1.0), "_usa": [], "_dibujos": []},
    ]
    m = {"W": 640, "H": 360, "tema": leer_tema(REPO_ESTILOS / "fronteras"), "medidas": {}, "planos": planos, "total": 1.0}
    f = tmp_path / "Mis vídeos ñ" / "montaje.json"; f.parent.mkdir()
    f.write_text(json.dumps(m, ensure_ascii=False), "utf-8")
    return f


@pytest.mark.lento
def test_video_tiene_los_fotogramas(montaje, tmp_path):
    out = montaje.parent / "t.mp4"
    video(montaje, out, 0, 30)
    cap = cv2.VideoCapture(str(out))
    assert int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) == 30
    assert (cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (640, 360)


@pytest.mark.lento
def test_hoja_dos_capturas_por_plano(montaje, tmp_path):
    hoja(montaje, tmp_path / "h")
    assert sorted(p.name for p in (tmp_path / "h").glob("*.jpg")) == ["p001_1.jpg", "p001_2.jpg", "p002_1.jpg", "p002_2.jpg"]


@pytest.mark.lento
def test_hoja_solo_los_planos_pedidos(montaje, tmp_path):
    hoja(montaje, tmp_path / "h", solo={2})
    assert sorted(p.name for p in (tmp_path / "h").glob("*.jpg")) == ["p002_1.jpg", "p002_2.jpg"]


@pytest.mark.lento
def test_datos_devuelve_planos(montaje, tmp_path):
    datos(montaje, tmp_path / "e.json")
    assert [p["plano"] for p in json.loads((tmp_path / "e.json").read_text("utf-8"))] == ["libre", "cuenta"]


@pytest.mark.lento
def test_error_de_plantilla_nombra_el_plano(montaje, tmp_path):
    m = json.loads(montaje.read_text("utf-8")); m["planos"][1]["titulo"] = "X @no dicho"
    montaje.write_text(json.dumps(m, ensure_ascii=False), "utf-8")
    with pytest.raises(RuntimeError, match="plano 2"):
        datos(montaje, tmp_path / "e.json")


def test_falta_ffmpeg_se_explica(montaje, tmp_path):
    with pytest.raises(FaltaComponente, match="ffmpeg"):
        video(montaje, tmp_path / "t.mp4", 0, 5, ffmpeg="no-existe-ffmpeg")


@pytest.mark.parametrize("ya_puesta, existe, esperado", [(None, True, "navegador"), (None, False, None), ("otra", True, "otra")])
def test_usa_el_chromium_del_programa(tmp_path, monkeypatch, ya_puesta, existe, esperado):
    import os
    from motor.montaje.render import usar_navegador_propio
    monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(tmp_path))
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", "x"); monkeypatch.delenv("PLAYWRIGHT_BROWSERS_PATH")   # que se restaure al final
    if ya_puesta:
        monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", ya_puesta)
    if existe:
        (tmp_path / "navegador").mkdir()
    usar_navegador_propio()
    assert os.environ.get("PLAYWRIGHT_BROWSERS_PATH") == (str(tmp_path / "navegador") if esperado == "navegador" else esperado)


@pytest.mark.lento
@pytest.mark.parametrize("a, prefijo, al_empezar, al_final", [(1, "-", "-1", "-1"), (30, "-", "0", "-30"), (30, "", "0", "30")])
def test_el_contador_no_ensena_menos_cero(montaje, a, prefijo, al_empezar, al_final):
    """«Faltaba un día» contaba de 0 a 1 y dejaba «-0» en pantalla casi toda la escena."""
    from playwright.sync_api import sync_playwright
    from motor.montaje import render
    m = json.loads(montaje.read_text("utf-8")); m["planos"][1].update(a=a, prefijo=prefijo, texto="DÍA")
    with sync_playwright() as pw:
        nav = pw.chromium.launch(); pag = nav.new_page(viewport={"width": 640, "height": 360})
        pag.goto((render.AQUI / "index.html").as_uri()); pag.evaluate("m => preparar(m)", m); pag.evaluate("cargar(0.5, 1.0)")

        def numero(t):
            pag.evaluate("t => seek(t)", t)
            return pag.evaluate("document.body.textContent").split("DÍA")[0].split()[-1]
        assert (numero(0.58), numero(0.98)) == (al_empezar, al_final)
        nav.close()
