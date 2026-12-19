from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from conftest import cfg_de_prueba
from motor import klein
from motor.estilo import REPO_ESTILOS, leer_tema
from motor.miniatura import componer_palabra, componer_pegatinas, miniatura

F, C = REPO_ESTILOS / "fronteras", REPO_ESTILOS / "codigo"
LILITA, ANTON, MONTSERRAT = F / "fonts" / "LilitaOne.ttf", C / "fonts" / "Anton-Regular.ttf", C / "fonts" / "Montserrat-ExtraBold.ttf"


def img_color(ruta: Path, tam, color) -> Path:
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", tam, color).save(ruta)
    return Path(ruta)


def img_circulo_en_blanco(ruta: Path, tam) -> Path:
    im = Image.new("RGB", tam, (250, 250, 250))
    w, h = tam
    ImageDraw.Draw(im).ellipse((w * 0.2, h * 0.2, w * 0.8, h * 0.8), fill=(200, 40, 40), outline=(0, 0, 0), width=8)
    im.save(ruta)
    return Path(ruta)


def amarillo_en(im, zona) -> bool:
    a = np.asarray(im.convert("RGB").crop(zona)).astype(int)
    return bool(((a[..., 0] > 230) & (a[..., 1] > 180) & (a[..., 2] < 80)).sum() > 500)


@pytest.fixture
def dibujos_falsos(monkeypatch):
    llamadas = []
    def dibujar(cfg, p, refs, destino, w, h, s):
        llamadas.append({"prompt": p, "refs": refs, "destino": destino, "tam": (w, h), "semilla": s})
        if "white background" in p or "pure white" in p:
            img_circulo_en_blanco(destino, (w, h))
        else:
            img_color(destino, (w, h), (90, 140, 200))
    monkeypatch.setattr(klein, "dibujar", dibujar)
    monkeypatch.setattr(klein, "arrancar", lambda cfg: False)
    monkeypatch.setattr(klein, "subir", lambda cfg, r, n: n)
    return llamadas


def test_pegatinas_tamano_y_texto(tmp_path):
    fondo = img_color(tmp_path / "f.png", (1344, 768), (90, 140, 200))
    pj = img_circulo_en_blanco(tmp_path / "p.png", (832, 1216))
    out = componer_pegatinas(fondo, [pj], {"texto": ["7.000", "VS 80.000"], "acento": "LA ÚLTIMA NOCHE"}, tmp_path / "m.png", LILITA)
    im = Image.open(out)
    assert im.size == (1280, 720)
    assert amarillo_en(im, (0, 0, 640, 360))            # la cifra va en amarillo arriba a la izquierda
    assert not amarillo_en(im, (900, 0, 1280, 200))


def test_palabra_tamano_y_oro(tmp_path):
    fondo = img_color(tmp_path / "f.png", (1536, 640), (0, 0, 0))
    out = componer_palabra(fondo, {"palabra": "CICERÓN", "etiqueta": "DEBÍA MILLONES"}, tmp_path / "Mis vídeos ñ" / "m.png",
                           ANTON, {"oro": "#edb92e", "crema": "#f1e6cf"}, MONTSERRAT)
    im = Image.open(out)
    assert im.size == (1280, 720)
    centro = np.asarray(im.convert("RGB").crop((340, 200, 940, 330))).astype(int)
    assert ((centro[..., 0] > 200) & (centro[..., 2] < 150)).sum() > 2000   # la palabra dorada en el centro


def test_miniatura_elige_plantilla_y_no_redibuja(tmp_path, dibujos_falsos):
    cfg = cfg_de_prueba(tmp_path)
    m = {"texto": ["A"], "fondo": "x", "personajes": ["y"], "variantes": 2}
    salidas = miniatura(m, tmp_path / "v", F, leer_tema(F), cfg)
    assert [p.name for p in salidas] == ["miniatura.png", "miniatura_v2.png"] and len(dibujos_falsos) == 4
    assert all(Image.open(p).size == (1280, 720) for p in salidas)
    assert sorted(d["semilla"] for d in dibujos_falsos) == [500, 501, 900, 910]
    pj = next(d for d in dibujos_falsos if d["semilla"] == 900)
    assert pj["tam"] == (832, 1216) and "pure white" in pj["prompt"] and len(pj["refs"]) == len(leer_tema(F)["ref_defecto"])
    fondo = next(d for d in dibujos_falsos if d["semilla"] == 500)
    assert "Plain solid" not in fondo["prompt"]          # el fondo es un paisaje, no un color liso
    miniatura(m, tmp_path / "v", F, leer_tema(F), cfg)
    assert len(dibujos_falsos) == 4                       # la segunda vez no dibuja


def test_principal_elige_cual_es_miniatura_png(tmp_path, dibujos_falsos):
    m = {"texto": ["A"], "fondo": "x", "personajes": [], "variantes": 3, "principal": 2}
    salidas = miniatura(m, tmp_path, F, leer_tema(F), cfg_de_prueba(tmp_path))
    assert [p.name for p in salidas] == ["miniatura.png", "miniatura_v1.png", "miniatura_v3.png"]


def test_otro_prompt_vuelve_a_dibujar(tmp_path, dibujos_falsos):
    cfg = cfg_de_prueba(tmp_path)
    miniatura({"texto": ["A"], "fondo": "x", "personajes": [], "variantes": 1}, tmp_path, F, leer_tema(F), cfg)
    miniatura({"texto": ["A"], "fondo": "otro", "personajes": [], "variantes": 1}, tmp_path, F, leer_tema(F), cfg)
    assert len(dibujos_falsos) == 2


def test_palabra_de_codigo(tmp_path, dibujos_falsos):
    m = {"etiqueta": "DEBÍA MILLONES", "palabra": "CICERÓN", "prompt": "a roman mansion, gold line art on pure black", "variantes": 2}
    salidas = miniatura(m, tmp_path, C, leer_tema(C), cfg_de_prueba(tmp_path))
    assert [p.name for p in salidas] == ["miniatura.png", "miniatura_v2.png"]
    assert [d["tam"] for d in dibujos_falsos] == [(1536, 640)] * 2 and all(d["refs"] == [] for d in dibujos_falsos)
    assert "pure black background" in dibujos_falsos[0]["prompt"]
