"""Lo que lee quien llega al repositorio: README, avisos y licencia."""
import re

from conftest import RAIZ


def _leer(n: str) -> str:
    return (RAIZ / n).read_text("utf-8")


def test_readme_tiene_lo_que_debe():
    r = _leer("README.md")
    assert "irm https://raw.githubusercontent.com/Jomacogo/explicador-studio/main/instalar.ps1 | iex" in r
    assert "Hecho por José M. Correa (Jomacogo)" in r
    for x in ("4 GB", "16 GB", "Windows 10/11", "30 GB", "sin probar"):
        assert x in r, x
    fotos = re.findall(r"\((docs/fotos/[^)]+\.png)\)", r)
    assert len(fotos) >= 4 and all((RAIZ / f).exists() for f in fotos)
    assert "<!--" not in r   # no quedó nada por llenar


def test_los_enlaces_a_archivos_existen():
    for doc in ("README.md", "AVISOS.md"):
        for destino in re.findall(r"\]\(([^)#]+)\)", _leer(doc)):
            assert destino.startswith("https://") or (RAIZ / destino).exists(), f"{doc}: {destino}"


def test_avisos_tiene_las_licencias():
    a = _leer("AVISOS.md")
    for x in ("Apache 2.0", "GPL-3.0", "SIL OFL", "Natural Earth", "Wikimedia Commons", "MIT", "ComfyUI-GGUF", "ffmpeg"):
        assert x in a, x


def test_licencia_con_creditos():
    assert "Copyright (c) 2026 José M. Correa (Jomacogo)" in _leer("LICENSE")
