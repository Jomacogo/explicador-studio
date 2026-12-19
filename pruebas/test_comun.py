"""Descargas que se retoman, se comprueban y avisan su avance; procesos sin ventana."""
import hashlib
import http.client
import re
import sys
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

from motores import comun

DATOS = bytes(range(256)) * (3_000_000 // 256)


@pytest.fixture
def servidor_archivo():
    s = SimpleNamespace(datos=DATOS, sha=hashlib.sha256(DATOS).hexdigest(), pidio_range=False, cortar_en=None, pedidos=0)

    class M(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            s.pedidos += 1
            desde = 0
            if r := self.headers.get("Range"):
                s.pidio_range = True
                desde = int(r.split("=")[1].rstrip("-"))
                if desde >= len(DATOS):
                    self.send_response(416); self.send_header("Content-Length", "0"); self.end_headers()
                    return
                self.send_response(206)
            else:
                self.send_response(200)
            cuerpo = DATOS[desde:]
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo[:s.cortar_en] if s.cortar_en else cuerpo)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), M)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    s.url = f"http://127.0.0.1:{srv.server_address[1]}/m.bin"
    yield s
    srv.shutdown()
    srv.server_close()


def test_bajar_sigue_donde_quedo(tmp_path, servidor_archivo):
    (tmp_path / "m.bin.parcial").write_bytes(servidor_archivo.datos[:1_000_000])
    comun.bajar(servidor_archivo.url, tmp_path / "m.bin", sha256=servidor_archivo.sha)
    assert (tmp_path / "m.bin").read_bytes() == servidor_archivo.datos and servidor_archivo.pidio_range


def test_bajar_danada_se_borra_y_lo_dice(tmp_path, servidor_archivo):
    with pytest.raises(RuntimeError, match=r"^La descarga de m\.bin llegó dañada; vuelve a darle a Instalar\.$"):
        comun.bajar(servidor_archivo.url, tmp_path / "m.bin", sha256="0" * 64, nombre="m.bin")
    assert not (tmp_path / "m.bin").exists() and not (tmp_path / "m.bin.parcial").exists()


def test_bajar_cortada_no_queda_como_lista_y_se_retoma(tmp_path, servidor_archivo, monkeypatch):
    monkeypatch.setattr(comun, "ESPERAS", ())
    servidor_archivo.cortar_en = 500_000
    with pytest.raises(OSError):
        comun.bajar(servidor_archivo.url, tmp_path / "m.bin", nombre="m.bin")
    assert not (tmp_path / "m.bin").exists() and (tmp_path / "m.bin.parcial").stat().st_size == 500_000
    servidor_archivo.cortar_en = None
    comun.bajar(servidor_archivo.url, tmp_path / "m.bin", sha256=servidor_archivo.sha)
    assert (tmp_path / "m.bin").read_bytes() == servidor_archivo.datos


def test_bajar_sigue_sola_cuando_se_corta(tmp_path, servidor_archivo, monkeypatch, capsys):
    """Bajando 2,5 GB de verdad la conexión se quedó muda a los 500 MB: no se le pide a la persona que vuelva a darle."""
    esperas = []
    monkeypatch.setattr(comun.time, "sleep", esperas.append)
    servidor_archivo.cortar_en = 500_000   # seis cortes seguidos: mientras avance, se sigue
    comun.bajar(servidor_archivo.url, tmp_path / "m.bin", sha256=servidor_archivo.sha, nombre="m.bin")
    assert (tmp_path / "m.bin").read_bytes() == servidor_archivo.datos
    assert servidor_archivo.pedidos == 6 and esperas == [comun.ESPERAS[0]] * 5
    assert "Se cortó la descarga de m.bin. Sigo desde donde quedó en 2 s…" in capsys.readouterr().out


def test_bajar_se_rinde_si_no_llega_nada(tmp_path, servidor_archivo, monkeypatch):
    esperas = []
    monkeypatch.setattr(comun.time, "sleep", esperas.append)
    with pytest.raises(OSError):
        comun.bajar("http://127.0.0.1:9/nada", tmp_path / "m.bin")
    assert esperas == list(comun.ESPERAS)


def test_una_respuesta_cortada_tambien_es_la_conexion(tmp_path, monkeypatch):
    def abrir(*a, **k):
        raise http.client.IncompleteRead(b"")
    monkeypatch.setattr(comun.urllib.request, "urlopen", abrir)
    monkeypatch.setattr(comun, "ESPERAS", ())
    with pytest.raises(ConnectionError):   # lo que la pantalla explica como «Se cortó la conexión»
        comun.bajar("http://127.0.0.1:9/nada", tmp_path / "m.bin")


@pytest.mark.parametrize("falla", [OSError(28, "No space left on device"), urllib.error.HTTPError("u", 404, "no está", {}, None)])
def test_bajar_no_insiste_si_no_es_la_conexion(tmp_path, monkeypatch, falla):
    def abrir(*a, **k):
        raise falla
    monkeypatch.setattr(comun.urllib.request, "urlopen", abrir)
    monkeypatch.setattr(comun.time, "sleep", lambda s: pytest.fail("no debía esperar"))
    with pytest.raises(OSError):
        comun.bajar("http://127.0.0.1:9/nada", tmp_path / "m.bin")


def test_parcial_ya_completo_solo_se_comprueba(tmp_path, servidor_archivo):
    """Se cerró el programa justo entre terminar de bajar y comprobar la suma."""
    (tmp_path / "m.bin.parcial").write_bytes(servidor_archivo.datos)
    comun.bajar(servidor_archivo.url, tmp_path / "m.bin", sha256=servidor_archivo.sha)
    assert (tmp_path / "m.bin").read_bytes() == servidor_archivo.datos


def test_bajar_avisa_avance(tmp_path, servidor_archivo, capsys):
    comun.bajar(servidor_archivo.url, tmp_path / "m.bin", nombre="m.bin")
    lineas = re.findall(r"^descarga (\d+)/3 MB m\.bin$", capsys.readouterr().out, re.M)
    assert lineas[-1] == "3" and len(lineas) <= 4   # como mucho una por segundo, más la última


def test_sin_red_no_deja_listo(tmp_path, monkeypatch):
    monkeypatch.setattr(comun, "ESPERAS", ())
    with pytest.raises(OSError):
        comun.bajar("http://127.0.0.1:9/nada", tmp_path / "m.bin")
    assert not (tmp_path / "m.bin").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="ventanas de Windows")
def test_uv_sin_ventana(monkeypatch):
    vistos = []
    monkeypatch.setattr(comun.subprocess, "run", lambda *a, **k: vistos.append((a, k)) or SimpleNamespace(returncode=0))
    monkeypatch.setenv("EXPLICADOR_UV", sys.executable)
    comun.uv("--version")
    (orden,), k = vistos[0]
    assert orden == [sys.executable, "--version"] and k["creationflags"] & 0x08000000 and not k["creationflags"] & 0x8


def test_uv_recien_instalado_aunque_no_este_en_el_path(monkeypatch, tmp_path):
    """El instalador acaba de poner uv en ~/.local/bin y el programa arrancó con el PATH de antes."""
    exe = tmp_path / ".local" / "bin" / ("uv.exe" if sys.platform == "win32" else "uv")
    exe.parent.mkdir(parents=True); exe.write_text("")
    monkeypatch.delenv("EXPLICADOR_UV", raising=False)
    monkeypatch.setattr(comun.shutil, "which", lambda n: None)
    monkeypatch.setattr(comun.Path, "home", lambda: tmp_path)
    assert comun.exe_uv() == str(exe)
