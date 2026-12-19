"""Nunca sale una ventana negra: ni el programa ni sus pruebas pueden abrir una consola visible."""
import re
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import RAIZ

ABRE = re.compile(r"cmd /[ck]|start \"\"|osascript|x-terminal|subprocess\.DETACHED_PROCESS|CREATE_NEW_CONSOLE|creationflags=0x0*1?[08]\b|shell=True|os\.system\(")


@pytest.mark.parametrize("orden, extra", [
    ('cmd /c start "" cmd /k "claude"', {}), (["cmd", "/c", "start", "", "algo"], {}),
    (["python"], {"creationflags": 0x10}), (["python"], {"creationflags": 0x8})])
def test_las_pruebas_no_pueden_abrir_consolas(orden, extra):
    with pytest.raises(AssertionError, match="ventana"):
        subprocess.Popen(orden, **extra)


def test_el_freno_no_estorba_a_los_programas_ocultos():
    extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
    assert subprocess.run([sys.executable, "-c", "print('hola')"], capture_output=True, text=True, **extra).stdout.strip() == "hola"


def test_el_programa_no_tiene_con_que_abrirlas():
    malos = [f"{f.relative_to(RAIZ)}: {m[0]}" for d in ("app", "motor", "motores") for f in Path(RAIZ, d).rglob("*.py")
             if (m := ABRE.search(f.read_text("utf-8")))]
    assert malos == []
