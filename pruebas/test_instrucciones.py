"""Las instrucciones que recibe Claude: completas y sin nada personal de nadie."""
import re
from pathlib import Path

import pytest

from conftest import patrones_locales

INS = Path(__file__).resolve().parent.parent / "instrucciones"
TODOS = ["comun", "guion", "tema", "dibujos", "revisar", "miniatura", "cambio", "sacar_shorts"]
PLANOS = ["escena", "versus", "retrato", "idea", "medida", "cuenta", "fichas", "mapa", "linea",
          "balanza", "archivo", "cita", "suma", "barras", "lista", "libre"]


def test_estan_todas():
    for n in TODOS:
        assert (INS / f"{n}.md").read_text("utf-8").strip(), n


def test_comun_prohibe_pedir_que_esperen():
    t = (INS / "comun.md").read_text("utf-8")
    for f in ["espera", "quédate", "hasta el final", "te lo cuento", "no te vayas", "sigue viendo", "ya lo verás"]:
        assert f in t, f
    assert "duración" in t and "fijos.json" in t


def test_guion_trae_el_formato_completo():
    t = (INS / "guion.md").read_text("utf-8")
    for p in PLANOS:
        assert f"| {p} |" in t, p
    for c in ["misterio: abre", "recuerda", "responde", "titulo", "descripcion", "etiquetas", "ejemplo.yaml",
              "14", "24", "80", "130", "gancho"]:
        assert c in t, c   # los números son los que revisa motor/guion.py


@pytest.mark.parametrize("n", TODOS)
def test_sin_nombres_de_nadie(n):
    t = (INS / f"{n}.md").read_text("utf-8").lower()
    for prohibido in patrones_locales():
        assert prohibido not in t, prohibido
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", t), "un correo"
