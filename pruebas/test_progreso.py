"""Avance leído de la salida del motor y tiempos estimados del perfil Máxima."""
import shutil

import pytest

from app import estimar
from app.progreso import Progreso
from motor import guion
from motor.estilo import REPO_ESTILOS, leer_tema


def test_dibujos():
    p = Progreso(); assert p.linea("  imagen 3/146 casa_11_ab12cd34")
    assert p.dict() == {"fase": "dibujos", "hecho": 3, "total": 146}


def test_voz_cuenta_solo_el_primer_intento():
    p = Progreso()
    for s in ["12:00:01 modelos listos en 50s; 30 clips", "12:00:40 intento 1 lote 1: 3 clips, 20s de audio en 30s",
              "12:01:10 intento 1 lote 2: 3 clips, 21s de audio en 31s", "12:02:00 intento 2 lote 1: 1 clips, 6s de audio en 9s"]:
        p.linea(s)
    assert p.dict() == {"fase": "voz", "hecho": 6, "total": 30}


def test_montaje_y_lineas_ajenas():
    p = Progreso(); assert not p.linea("aviso: dibujos que no se usan: x")
    p.linea("  montaje 40/400"); assert p.dict() == {"fase": "montaje", "hecho": 40, "total": 400}


@pytest.fixture(scope="module")
def g_fronteras(tmp_path_factory):
    c = tmp_path_factory.mktemp("f"); shutil.copy(REPO_ESTILOS / "fronteras" / "ejemplo" / "guion.yaml", c)
    return guion.armar(c, leer_tema(REPO_ESTILOS / "fronteras"))[0]


def test_estimaciones_calzan_con_lo_medido(g_fronteras):
    # medido: 1426 s con 73 imágenes de una semilla (≈ 90 s de arranque + 18,3 s por imagen); aquí son 2 semillas + 227 s de miniaturas
    assert 2700 <= estimar.segundos("dibujos", g_fronteras) <= 3300
    assert 1000 <= estimar.segundos("voz", g_fronteras) <= 1450          # medido: 1216 s
    assert 800 <= estimar.segundos("listo", g_fronteras) <= 1200         # medido: 812 + 174 + 4 s
    assert estimar.segundos("todo", g_fronteras) < estimar.segundos("dibujos", g_fronteras) + estimar.segundos("voz", g_fronteras) + estimar.segundos("listo", g_fronteras)


@pytest.fixture(scope="module")
def g_mini(tmp_path_factory):
    from conftest import DATOS
    c = tmp_path_factory.mktemp("m"); shutil.copy(DATOS / "guion_mini" / "guion.yaml", c)
    return guion.armar(c, leer_tema(REPO_ESTILOS / "fronteras"))[0]


def test_estimaciones_de_un_video_corto_cuentan_el_arranque(g_mini):
    # medido en la prueba real del aplicativo (16-dic, 5 planos, 28 palabras): dibujos 265 s, voz 142 s,
    # capturas 27 s, montaje 65 y 54 s; casi todo es arrancar (cargar la voz, abrir el navegador)
    assert 230 <= estimar.segundos("dibujos", g_mini) <= 400
    assert 100 <= estimar.segundos("voz", g_mini) <= 185
    assert 18 <= estimar.segundos("revisar", g_mini) <= 40
    assert 40 <= estimar.segundos("listo", g_mini) <= 85


def test_restante():
    assert estimar.restante(0, 0, 100, 60) is None and estimar.restante(0, 10, 100, 60) == 540


def test_g_aproximado_se_parece_a_un_guion_de_verdad():
    g = estimar.g_aproximado(1097, 2)
    assert 90 <= len(g["escenas"]) <= 100 and len(g["shorts"]) == 2
    assert 50 <= estimar.imagenes(g) <= 80


def test_tiempos_de_claude_calzan_con_la_muestra():
    # Prueba real del 17-dic (docs/pruebas/2026-12-plan-3.md): largo de 14 planos y 149 palabras, un short de 15 planos
    # y 124 palabras, 8 dibujos (12 imágenes con las verticales). Claude tardó: tema 25 s, guion ~300 s (con una vuelta
    # de corrección), elegir dibujos y miniatura 30 s, revisar 151 s (dos vueltas, con las capturas).
    def bloque(planos, palabras):
        return [{"t": " ".join(["x"] * (palabras // planos + (k < palabras % planos)))} for k in range(planos)]
    g = {"escenas": bloque(14, 149), "shorts": [{"escenas": bloque(15, 124)}],
         "dibujos": {f"d{k}": {} for k in range(8)}, "formas": {f"d{k}": ["h", "v"] for k in range(4)}}
    assert estimar.imagenes(g) == 12
    t = dict(estimar.fases_auto(g, set(estimar.FASES_AUTO), aleatorio=True))
    for fase, medido in {"tema": 25, "guion": 300, "elegir": 30, "revisar": 151}.items():
        assert medido * 0.75 <= t[fase] <= max(medido * 1.25, medido + 30), (fase, t[fase], medido)


def test_liviana_estima_menos_candidatos_pero_mas_lento():
    g = {"escenas": [{"t": "x y z"}], "shorts": [], "dibujos": {f"d{k}": {} for k in range(8)}, "formas": {}}
    completa = dict(estimar.fases("dibujos", g, {}))["dibujos"]
    liviana = dict(estimar.fases("dibujos", g, {}, nivel="liviana"))["dibujos"]
    assert liviana == pytest.approx((completa - estimar.COMFY_S) / 2 * estimar.FACTOR_DIBUJO["liviana"] + estimar.COMFY_S, abs=1)
    voz_g = dict(estimar.fases("voz", g, {}))["voz"]
    voz_p = dict(estimar.fases("voz", g, {}, voz="pequena"))["voz"]
    assert voz_p == pytest.approx(voz_g * estimar.FACTOR_VOZ["pequena"], abs=1)


def test_auto_tambien_sigue_el_nivel():
    g = {"escenas": [{"t": "x y z"}], "shorts": [], "dibujos": {f"d{k}": {} for k in range(8)}, "formas": {}}
    c = dict(estimar.fases_auto(g, set(estimar.FASES_AUTO), False))
    m = dict(estimar.fases_auto(g, set(estimar.FASES_AUTO), False, nivel="media", voz="pequena"))
    assert m["dibujos"] > c["dibujos"]
    assert m["voz"] == pytest.approx(c["voz"] * estimar.FACTOR_VOZ["pequena"], abs=1)


def test_video_medio_tarda_mas_en_niveles_livianos():
    c, m, l = (estimar.video_medio_s(n, v) for n, v in (("completa", "grande"), ("media", "pequena"), ("liviana", "pequena")))
    assert c < m and c < l and c > 20 * 60


def test_progreso_de_descarga():
    p = Progreso()
    assert p.linea("descarga 120/3500 MB flux.gguf") and p.dict() == {"fase": "descarga", "hecho": 120, "total": 3500}
