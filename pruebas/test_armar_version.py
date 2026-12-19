"""El zip de una versión: lo que necesita quien instala, y nada más."""
import subprocess
import sys
import tomllib
import zipfile

from PIL import Image

from conftest import RAIZ

PREFIJO = "explicador-studio/"


def _armar(tmp_path, *extra):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True, exist_ok=True)
    (dist / "index.html").write_text("<html>", "utf-8")
    (dist / "assets" / "a.js").write_text("1", "utf-8")
    return subprocess.run([sys.executable, "herramientas/armar_version.py", "--salida", str(tmp_path / "v.zip"), "--dist", str(dist),
                           *extra], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8",
                          creationflags=0x08000000 if sys.platform == "win32" else 0)


def test_zip_lleva_lo_justo(tmp_path):
    r = _armar(tmp_path, "--sin-compilar")
    assert r.returncode == 0, r.stderr
    z = zipfile.ZipFile(tmp_path / "v.zip")
    n = z.namelist()
    assert all(x.startswith(PREFIJO) for x in n) and len(n) == len(set(n))
    for x in ("instalar.ps1", "interfaz/dist/index.html", "interfaz/dist/assets/a.js", "app/icono.ico", "app/lanzador.py", "motor/voz.py",
              "motores/instalar.py", "instrucciones/guion.md", "pyproject.toml", "uv.lock", ".python-version", "LICENSE"):
        assert PREFIJO + x in n, x
    assert any(x.startswith(PREFIJO + "estilos/fronteras/") for x in n)
    sobran = ("docs/superpowers/", "docs/pruebas/", "pruebas/", "herramientas/", ".github/", "interfaz/src/", "interfaz/node_modules/", ".superpowers/")
    assert not [x for x in n if x.startswith(tuple(PREFIJO + s for s in sobran))]
    assert z.read(PREFIJO + "app/__main__.py").replace(b"\r\n", b"\n") == (RAIZ / "app" / "__main__.py").read_bytes().replace(b"\r\n", b"\n")


def test_sin_la_interfaz_compilada_no_arma_nada(tmp_path):
    r = subprocess.run([sys.executable, "herramientas/armar_version.py", "--salida", str(tmp_path / "v.zip"), "--dist", str(tmp_path / "nada"),
                        "--sin-compilar"], cwd=RAIZ, capture_output=True, text=True, encoding="utf-8",
                       creationflags=0x08000000 if sys.platform == "win32" else 0)
    assert r.returncode != 0 and "interfaz compilada" in r.stderr + r.stdout and not (tmp_path / "v.zip").exists()


def test_version_0_1_0():
    import json
    assert tomllib.loads((RAIZ / "pyproject.toml").read_text("utf-8"))["project"]["version"] == "0.1.0"
    propia = next(p for p in tomllib.loads((RAIZ / "uv.lock").read_text("utf-8"))["package"] if p["name"] == "explicador-studio")
    assert propia["version"] == "0.1.0"
    assert json.loads((RAIZ / "interfaz" / "package.json").read_text("utf-8"))["version"] == "0.1.0"


def test_icono_con_todos_los_tamanos():
    with Image.open(RAIZ / "app" / "icono.ico") as im:
        assert im.info["sizes"] == {(16, 16), (32, 32), (48, 48), (256, 256)}


def test_el_instalador_no_lleva_bom_ni_signos_que_lo_rompan():
    """Con BOM, `irm … | iex` empieza con un error rojo. Y leído como ANSI (PowerShell 5.1 con -File) hay letras cuyos
    bytes son comillas para PowerShell: — “ ” ‘ ’ Ó Ñ."""
    b = (RAIZ / "instalar.ps1").read_bytes()
    assert not b.startswith(b"\xef\xbb\xbf")
    assert not set(b.decode("utf-8")) & set("—–“”‘’ÓÑ")
