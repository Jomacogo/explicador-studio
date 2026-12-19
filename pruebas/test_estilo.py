import shutil

import pytest

from conftest import RAIZ, cfg_de_prueba, patrones_locales
from motor.estilo import REPO_ESTILOS, buscar, leer_tema, validar
from motor.guion import armar


@pytest.mark.parametrize("nombre", ["fronteras", "codigo"])
def test_estilos_incluidos_completos(nombre):
    assert validar(REPO_ESTILOS / nombre) == []


def test_validar_dice_que_falta(tmp_path):
    shutil.copytree(REPO_ESTILOS / "fronteras", tmp_path / "e")
    (tmp_path / "e" / "narrador" / "duda.png").unlink()
    assert validar(tmp_path / "e") == ["falta la pose del presentador «duda» (narrador/duda.png)"]


def test_validar_sin_tema(tmp_path):
    (tmp_path / "e").mkdir()
    assert validar(tmp_path / "e") == ["falta tema.json"]


def test_buscar_estilo(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    assert buscar("codigo", cfg) == REPO_ESTILOS / "codigo"
    with pytest.raises(FileNotFoundError, match="fronteras"):
        buscar("nada", cfg)


def test_buscar_prefiere_el_propio_y_acepta_rutas(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    propio = cfg.datos / "estilos" / "codigo"; propio.mkdir(parents=True)
    assert buscar("codigo", cfg) == propio
    assert buscar(str(REPO_ESTILOS / "fronteras"), cfg) == REPO_ESTILOS / "fronteras"


def test_leer_tema_pone_la_fuente():
    t = leer_tema(REPO_ESTILOS / "fronteras")
    assert t["fuente_url"].startswith("file:") and t["fuente_url"].endswith("Oswald.ttf")


@pytest.mark.parametrize("nombre", ["fronteras", "codigo"])
def test_guion_de_ejemplo_se_arma_y_no_nombra_canales(tmp_path, nombre):
    (tmp_path / "v").mkdir()
    shutil.copy(REPO_ESTILOS / nombre / "ejemplo" / "guion.yaml", tmp_path / "v")
    texto = (tmp_path / "v" / "guion.yaml").read_text("utf-8").lower()
    for canal in (*patrones_locales(), "{url:", "serie"):
        assert canal not in texto
    g, _ = armar(tmp_path / "v", leer_tema(REPO_ESTILOS / nombre))
    assert len(g["escenas"]) > 50 and g["shorts"]


def test_ningun_archivo_de_estilo_queda_fuera_de_git():
    import subprocess
    archivos = [str(p.relative_to(RAIZ)) for p in (RAIZ / "estilos").rglob("*") if p.is_file()]
    r = subprocess.run(["git", "check-ignore", "--no-index", *archivos], cwd=RAIZ, capture_output=True, text=True)
    assert r.stdout.split() == []
