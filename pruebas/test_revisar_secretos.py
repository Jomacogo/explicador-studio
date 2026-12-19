import subprocess
import sys

from conftest import RAIZ

sys.path.insert(0, str(RAIZ / "herramientas"))
from revisar_secretos import buscar  # noqa: E402


def test_encuentra_secretos(tmp_path):
    (tmp_path / "client_secret_1.json").write_text("{}")
    (tmp_path / "sub").mkdir(); (tmp_path / "sub" / "token.json").write_text("{}")
    (tmp_path / "ok.py").write_text("x = 1")
    (tmp_path / "ruta.py").write_text('R = r"C:\\Users\\usuarioX\\algo"')
    (tmp_path / "t.json").write_text('{"refresh_token": "abc"}')
    assert sorted(buscar(tmp_path, ["usuarioX", "refresh_token"])) == ["client_secret_1.json", "ruta.py", "sub/token.json", "t.json"]


def test_respeta_venv_y_docs_internos(tmp_path):
    (tmp_path / ".venv").mkdir(); (tmp_path / ".venv" / "token.json").write_text("{}")
    for d in ("superpowers", "pruebas"):
        (tmp_path / "docs" / d).mkdir(parents=True); (tmp_path / "docs" / d / "d.md").write_text("usuarioX")
    assert buscar(tmp_path, ["usuarioX"]) == []


def test_sin_distinguir_mayusculas_y_binarios(tmp_path):
    (tmp_path / "a.txt").write_text("Ruta de USUARIOX")
    (tmp_path / "b.png").write_bytes(b"\x89PNG\x00usuariox")
    assert buscar(tmp_path, ["usuarioX"]) == ["a.txt"]


def test_linea_de_comandos_sale_con_1(tmp_path):
    (tmp_path / ".env").write_text("CLAVE=1")
    r = subprocess.run([sys.executable, str(RAIZ / "herramientas" / "revisar_secretos.py"), str(tmp_path)],
                       capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and ".env" in r.stdout
