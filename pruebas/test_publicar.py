"""La copia que se publica: historia limpia de un solo commit, sin documentos internos ni datos personales."""
import os
import subprocess
import sys

import pytest

from conftest import RAIZ

sys.path.insert(0, str(RAIZ / "herramientas"))
import publicar  # noqa: E402

OCULTO = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def _git(carpeta, *a) -> str:
    r = subprocess.run(["git", "-C", str(carpeta), *a], capture_output=True, text=True, encoding="utf-8", **OCULTO)
    assert r.returncode == 0, r.stderr
    return r.stdout


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    for f, t in {"README.md": "# Hola", "app/a.py": "x = 1\n", "docs/superpowers/x.md": "plan", "docs/pruebas/y.md": "informe", "docs/fotos/crear.png": "foto",
                 "pruebas/test_a.py": "def test_a(): pass\n", "pyproject.toml": '[project]\nname = "explicador-studio"\nversion = "0.1.0"\n'}.items():
        (r / f).parent.mkdir(parents=True, exist_ok=True)
        (r / f).write_text(t, "utf-8")
    _git(tmp_path, "init", "-q", "-b", "main", str(r))
    _git(r, "config", "user.name", "Persona"); _git(r, "config", "user.email", "persona@correo.example"); _git(r, "add", "-A")
    _git(r, "commit", "-q", "-m", "uno"); _git(r, "commit", "-q", "--allow-empty", "-m", "dos")
    (r / "app" / "a.py").write_text("sin guardar", "utf-8")
    return r


def test_publicar_arma_copia_limpia(repo, tmp_path):
    pub = tmp_path / "pub"
    assert publicar.main(["--destino", str(pub), "--repo", str(repo)]) == 0
    assert sorted(_git(pub, "ls-files").split()) == ["README.md", "app/a.py", "docs/fotos/crear.png", "pruebas/test_a.py", "pyproject.toml"]
    assert (pub / "app" / "a.py").read_text("utf-8") == "x = 1\n"   # lo de main, no lo que estaba a medias
    log = _git(pub, "log", "--format=%an <%ae>%n%cn <%ce>%n%B")
    assert log.count("Explicador Studio 0.1.0") == 1 and len(_git(pub, "log", "--oneline").splitlines()) == 1
    assert "Co-Authored-By: Claude" in log and "persona@correo.example" not in log   # su correo no queda público
    assert log.count("@users.noreply.github.com>") == 2 and _git(pub, "branch", "--show-current").strip() == "main"
    assert _git(pub, "status", "--porcelain") == "" and _git(pub, "remote") == ""


def test_publicar_se_detiene_con_un_secreto(repo, tmp_path, capsys):
    (repo / "app" / "clave.json").write_text('{"%s_token": "1"}' % "refresh", "utf-8")   # partido: el revisor también lee este archivo
    _git(repo, "add", "app/clave.json"); _git(repo, "commit", "-q", "-m", "tres")
    assert publicar.main(["--destino", str(tmp_path / "pub"), "--repo", str(repo)]) == 1
    assert not (tmp_path / "pub" / ".git").exists() and "app/clave.json" in capsys.readouterr().out


def test_publicar_no_pisa_una_carpeta(repo, tmp_path):
    (tmp_path / "pub").mkdir(); (tmp_path / "pub" / "algo.txt").write_text("mío", "utf-8")
    with pytest.raises(SystemExit, match="ya tiene cosas"):
        publicar.main(["--destino", str(tmp_path / "pub"), "--repo", str(repo)])
    assert os.listdir(tmp_path / "pub") == ["algo.txt"]
