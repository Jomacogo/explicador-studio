"""Desinstalar: borra la carpeta del programa y los atajos, y nada de lo que esté fuera o enlazado."""
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import desinstalar
from app.desinstalar import borrar
from conftest import cliente_de_prueba

solo_windows = pytest.mark.skipif(sys.platform != "win32", reason="uniones de carpeta de Windows")


@pytest.fixture
def raiz(tmp_path):
    r = tmp_path / "Jósé Peña con espacios" / "ExplicadorStudio"
    (r / "modelos").mkdir(parents=True)
    (r / "modelos" / "a.bin").write_bytes(b"x")
    (r / "programa").mkdir()
    (r / "programa" / ".instalado").write_text("", "utf-8")   # la marca que deja el instalador junto al código
    return r


@solo_windows
def test_borra_la_raiz_y_los_atajos_pero_no_lo_enlazado(tmp_path, raiz):
    import _winapi
    ajeno = tmp_path / "ComfyUI" / "models"
    ajeno.mkdir(parents=True)
    (ajeno / "klein.safetensors").write_bytes(b"y")
    _winapi.CreateJunction(str(ajeno), str(raiz / "modelos" / "enlace"))
    atajo = tmp_path / "Escritorio" / "Explicador Studio.lnk"
    atajo.parent.mkdir()
    atajo.write_bytes(b"lnk")
    assert borrar(raiz, [atajo], None) == []
    assert not raiz.exists() and not atajo.exists() and (ajeno / "klein.safetensors").read_bytes() == b"y"
    assert raiz.parent.exists()   # solo su carpeta, no la de arriba


@solo_windows
def test_si_la_raiz_misma_es_un_enlace_solo_quita_el_enlace(tmp_path, raiz):
    import _winapi
    union = tmp_path / "ExplicadorStudio"
    _winapi.CreateJunction(str(raiz), str(union))
    assert borrar(union, [], None) == []
    assert not os.path.lexists(union) and (raiz / "modelos" / "a.bin").exists()


def test_borra_archivos_de_solo_lectura(raiz):
    f = raiz / "modelos" / "a.bin"
    f.chmod(stat.S_IREAD)   # así deja git sus archivos
    assert borrar(raiz, [], None) == [] and not raiz.exists()


@solo_windows
def test_lo_que_no_pudo_borrar_lo_dice_y_borra_el_resto(raiz):
    (raiz / "otro.txt").write_text("x", "utf-8")
    with open(raiz / "modelos" / "a.bin", "rb"):   # abierto por otro programa
        quedan = borrar(raiz, [], None, plazo_s=1)
    assert str(raiz / "modelos" / "a.bin") in quedan and not (raiz / "otro.txt").exists()


def test_espera_a_que_cierre_el_programa(raiz):
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(2)"],
                         **({"creationflags": 0x08000000} if sys.platform == "win32" else {}))
    t0 = time.time()
    assert borrar(raiz, [], p.pid) == []
    assert time.time() - t0 >= 1.5 and p.poll() is not None


def test_solo_borra_atajos_de_verdad(tmp_path, raiz):
    """La lista sale de un archivo: si alguien la cambió, no sirve para borrar otra cosa."""
    ajeno = tmp_path / "tesis.docx"
    ajeno.write_text("no", "utf-8")
    borrar(raiz, [ajeno, tmp_path], None)
    assert ajeno.exists() and tmp_path.exists()


@pytest.mark.parametrize("falta", ["marca", "carpeta de usuario"])
def test_se_niega_si_no_es_la_carpeta_del_programa(tmp_path, raiz, falta, monkeypatch):
    if falta == "marca":
        (raiz / "programa" / ".instalado").unlink()
    else:
        monkeypatch.setattr(Path, "home", lambda: raiz / "modelos")   # la raíz contiene la carpeta de la persona
    with pytest.raises(ValueError):
        borrar(raiz, [], None)
    assert (raiz / "modelos" / "a.bin").exists()


def test_funciona_como_programa_suelto(tmp_path, raiz):
    """Corre desde una copia en TEMP, sin el resto del código y con el Python base."""
    copia = tmp_path / "copia.py"
    copia.write_bytes(Path(desinstalar.__file__).read_bytes())
    r = subprocess.run([sys.executable, "-I", str(copia), "--raiz", str(raiz)], capture_output=True, cwd=tmp_path,
                       env={**os.environ, "TEMP": str(tmp_path), "TMP": str(tmp_path)},
                       **({"creationflags": 0x08000000} if sys.platform == "win32" else {}))
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    assert not raiz.exists() and (tmp_path / "explicador-desinstalar.log").exists()


# --- la API ----------------------------------------------------------------------------------------------------------

@pytest.fixture
def instalado(tmp_path, monkeypatch):
    """Un programa instalado de mentira (carpeta con su marca y atajos) y un Popen que solo anota."""
    c = cliente_de_prueba(tmp_path)
    cfg = c.app.state.cfg
    (cfg.programa / "programa").mkdir(parents=True, exist_ok=True)
    (cfg.programa / "programa" / ".instalado").write_text("", "utf-8")
    (cfg.programa / "atajos.json").write_text(json.dumps({"atajos": ["C:/x/Explicador Studio.lnk"]}), "utf-8")
    vistos = []
    monkeypatch.setattr(desinstalar.subprocess, "Popen", lambda o, **k: vistos.append((o, k)))
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    c.app.state.servidor = SimpleNamespace(should_exit=False)
    return SimpleNamespace(c=c, cfg=cfg, vistos=vistos)


def test_lo_que_borra_y_lo_que_deja(instalado):
    r = instalado.c.get("/api/desinstalar").json()
    assert str(instalado.cfg.programa) in r["borra"] and "C:/x/Explicador Studio.lnk" in r["borra"]
    assert str(instalado.cfg.datos) in r["deja"] and "Claude Code" in r["explicacion"]


def test_no_desinstala_con_trabajo_en_marcha(instalado, monkeypatch):
    monkeypatch.setattr(instalado.c.app.state.cola, "ocupada", lambda: True)
    r = instalado.c.post("/api/desinstalar", json={"confirmar": True})
    assert r.status_code == 409 and r.json()["mensaje"] == "Hay un trabajo en marcha: espera a que termine para desinstalar."
    assert not instalado.vistos


def test_sin_confirmar_no_hace_nada(instalado):
    assert instalado.c.post("/api/desinstalar", json={"confirmar": False}).status_code == 422
    assert instalado.c.post("/api/desinstalar", json={}).status_code == 422 and not instalado.vistos


def test_lanza_el_borrador_oculto_y_cierra(instalado, tmp_path):
    r = instalado.c.post("/api/desinstalar", json={"confirmar": True})
    assert r.status_code == 200, r.text
    orden, k = instalado.vistos[0]
    assert Path(orden[1]).parent == tmp_path and Path(orden[1]).read_bytes() == Path(desinstalar.__file__).read_bytes()
    assert orden[orden.index("--raiz") + 1] == str(instalado.cfg.programa)
    assert orden[orden.index("--esperar") + 1] == str(os.getpid())
    if sys.platform == "win32":
        assert k["creationflags"] & 0x08000000 and not k["creationflags"] & 0x8
    assert instalado.c.app.state.servidor.should_exit is True
    assert Path(k["cwd"]) == tmp_path   # no desde la carpeta que va a borrar: Windows no la soltaría


def test_el_codigo_sin_instalar_no_se_desinstala(instalado):
    """Quien lo corre desde una copia del repositorio no pierde nada por pulsar el botón."""
    (instalado.cfg.programa / "programa" / ".instalado").unlink()
    r = instalado.c.post("/api/desinstalar", json={"confirmar": True})
    assert r.status_code == 409 and not instalado.vistos


def test_si_el_python_vive_adentro_se_borra_a_mano(instalado, monkeypatch):
    monkeypatch.setattr(desinstalar.sys, "_base_executable", str(instalado.cfg.programa / "python" / "python.exe"))
    r = instalado.c.post("/api/desinstalar", json={"confirmar": True})
    assert r.status_code == 409
    assert r.json()["mensaje"] == f"No puedo desinstalar desde aquí: borra la carpeta {instalado.cfg.programa} a mano."
    assert not instalado.vistos


def test_si_los_videos_estan_adentro_no_se_borran(instalado):
    """Si alguien puso la carpeta de datos dentro de la del programa, desinstalar se llevaría sus videos."""
    instalado.c.app.state.cfg.datos = instalado.cfg.programa / "mis videos"
    r = instalado.c.post("/api/desinstalar", json={"confirmar": True})
    assert r.status_code == 409 and "videos" in r.json()["mensaje"] and not instalado.vistos


@solo_windows
def test_la_ventana_abierta_se_espera_y_se_puede_repetir(raiz):
    """Se desinstala desde la propia ventana: lo demás se borra ya, y su carpeta en cuanto la persona la cierre."""
    (raiz / "ventana").mkdir(); (raiz / "ventana" / "lockfile").write_text("x")
    with open(raiz / "ventana" / "lockfile", "rb"):
        quedan = borrar(raiz, [], None, plazo_s=0.5, plazo_ventana_s=0.5)
    assert str(raiz / "ventana" / "lockfile") in quedan and not (raiz / "modelos").exists()
    assert (raiz / "programa" / ".instalado").exists()   # la marca se va de última: se puede volver a intentar
    h = open(raiz / "ventana" / "lockfile", "rb")
    threading.Timer(1.5, h.close).start()
    assert borrar(raiz, [], None, plazo_s=0.2, plazo_ventana_s=20) == [] and not raiz.exists()
