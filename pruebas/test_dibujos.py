import cv2
import numpy as np
import pytest

from conftest import DATOS, cfg_de_prueba
from motor import dibujos, guion, klein
from motor.dibujos import _trabajos, generar, recortar
from motor.estilo import REPO_ESTILOS, leer_tema

TEMA_F = leer_tema(REPO_ESTILOS / "fronteras")
REFS_F = REPO_ESTILOS / "fronteras" / "estilo"


def test_recortar_figura(tmp_path):
    im = np.full((300, 400, 3), (180, 210, 230), np.uint8); cv2.circle(im, (200, 150), 60, (20, 20, 20), -1)
    cv2.imwrite(str(tmp_path / "c.png"), im)
    m = recortar(tmp_path / "c.png", tmp_path / "r.png", entero=False)
    a = cv2.imread(str(tmp_path / "r.png"), cv2.IMREAD_UNCHANGED)
    assert a.shape[2] == 4 and a[0, 0, 3] == 0 and a[a.shape[0] // 2, a.shape[1] // 2, 3] >= 250
    assert 140 <= m["w"] <= 170


def test_no_pide_lo_que_ya_existe(tmp_path, monkeypatch):
    dib = {"casa": {"p": "a house", "fondo": "beige", "tipo": "suelto"}}
    for t in _trabajos(TEMA_F, dib, {}, tmp_path, (11, 12), REFS_F):
        t[3].parent.mkdir(parents=True, exist_ok=True); t[3].write_bytes(b"png")
    monkeypatch.setattr(klein, "arrancar", lambda *a, **k: pytest.fail("no debía arrancar ComfyUI"))
    assert len(generar(cfg_de_prueba(tmp_path), TEMA_F, dib, {}, tmp_path, REFS_F)) == 2


def test_generar_dibuja_lo_que_falta_y_sube_cada_referencia_una_vez(comfy_falso, tmp_path):
    dib = {"casa": {"p": "a house", "fondo": "beige", "tipo": "suelto"},
           "barco": {"p": "a boat", "fondo": "azul", "tipo": "escena"}}
    trab = generar(comfy_falso.cfg, TEMA_F, dib, {"barco": ["h", "v"]}, tmp_path / "d", REFS_F)
    assert len(trab) == 6 and len(comfy_falso.prompts) == 6 and len(comfy_falso.subidas) == 2
    assert all(t[3].exists() for t in trab)


@pytest.fixture(scope="module")
def g(tmp_path_factory):
    import shutil
    c = tmp_path_factory.mktemp("mini"); shutil.copy(DATOS / "guion_mini" / "guion.yaml", c)
    return guion.armar(c, TEMA_F)[0]


def img_color(ruta, tam, color):
    cv2.imwrite(str(ruta), np.full((tam[1], tam[0], 3), color[::-1], np.uint8))


def test_candidatos_solo_con_huella_actual(tmp_path, g):
    for t in dibujos._trabajos(TEMA_F, g["dibujos"], g["formas"], tmp_path, (11, 12), REFS_F):
        t[3].parent.mkdir(parents=True, exist_ok=True); img_color(t[3], (4, 4), (255, 0, 0))
    (tmp_path / "crudo" / "casa_13_deadbeef.png").write_bytes(b"viejo")
    assert dibujos.candidatos(TEMA_F, g["dibujos"], g["formas"], tmp_path, REFS_F) == {"casa": [11, 12], "casa__v": [11, 12]}


def test_generar_solo_pide_ese_dibujo(comfy_falso, tmp_path, g):
    dibujos.generar(comfy_falso.cfg, TEMA_F, g["dibujos"], g["formas"], tmp_path, REFS_F, (13, 14), {"casa": 11}, solo={"casa"})
    assert len(comfy_falso.prompts) == 2 and sorted(p.name.split("_")[1] for p in (tmp_path / "crudo").glob("casa_*")) == ["13", "14"]
