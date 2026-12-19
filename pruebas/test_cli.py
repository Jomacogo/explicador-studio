import shutil

import pytest
import yaml

from conftest import DATOS
from motor.__main__ import main


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    monkeypatch.setenv("EXPLICADOR_DATOS", str(tmp_path / "datos")); monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(tmp_path / "prog"))
    c = tmp_path / "Mis vídeos ñ" / "v"
    shutil.copytree(DATOS / "guion_mini", c)
    return c


def test_cli_armar_imprime_resumen(carpeta, capsys):
    assert main(["armar", str(carpeta), "--estilo", "fronteras"]) == 0
    assert "largo" in capsys.readouterr().out and (carpeta / "guion.json").exists()


def test_cli_armar_error(carpeta, capsys):
    y = yaml.safe_load((carpeta / "guion.yaml").read_text("utf-8")); y["largo"][0]["t"] = "Tenía 3 casas."
    (carpeta / "guion.yaml").write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    assert main(["armar", str(carpeta), "--estilo", "fronteras"]) == 2
    assert "largo plano 1" in capsys.readouterr().err


def test_cli_estilo_desconocido(carpeta, capsys):
    assert main(["armar", str(carpeta), "--estilo", "no-existe"]) == 2
    assert "fronteras" in capsys.readouterr().err


def test_cli_paso_desconocido():
    with pytest.raises(SystemExit):
        main(["volar", "x", "--estilo", "fronteras"])


def test_cli_pasa_solo(carpeta, monkeypatch):
    visto = {}
    monkeypatch.setattr("motor.__main__.ejecutar", lambda *a, **k: visto.update(k))
    assert main(["dibujos", str(carpeta), "13", "14", "--solo", "casa,casa__v", "--estilo", "fronteras"]) == 0
    assert visto["solo"] == ("casa", "casa__v")
