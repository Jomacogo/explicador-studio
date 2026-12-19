"""ffmpeg y Chromium propios, y el punto de entrada `python -m motores.instalar`."""
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import cfg_de_prueba
from motor.config import cargar
from motores import comun, montaje
from motores import instalar as entrada


def _zip_ffmpeg(url, destino, sha256=None, bytes_=None, nombre=None):
    assert url == montaje.FFMPEG["url"] and sha256 == montaje.FFMPEG["sha256"] and bytes_ == montaje.FFMPEG["bytes"]
    Path(destino).parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destino, "w") as z:
        for n in ("bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/ffplay.exe", "LICENSE"):
            z.writestr("ffmpeg-9.0.2-essentials_build/" + n, n)
    return Path(destino)


@pytest.fixture
def sin_red(monkeypatch):
    navegadores = []
    monkeypatch.setattr(comun, "bajar", _zip_ffmpeg)
    def chromium(carpeta):
        navegadores.append(carpeta)
        d = montaje.carpeta_chromium(carpeta); d.mkdir(parents=True); (d / "INSTALLATION_COMPLETE").write_text("")
    monkeypatch.setattr(montaje, "bajar_chromium", chromium)
    return navegadores


def test_ffmpeg_fijo_y_con_suma():
    f = montaje.FFMPEG
    assert f["url"].startswith("https://github.com/GyanD/codexffmpeg/releases/download/9.0.2/") and len(f["sha256"]) == 64


def test_montaje_baja_ffmpeg_y_guarda_la_ruta(tmp_path, sin_red):
    cfg = cfg_de_prueba(tmp_path)
    montaje.instalar(cfg)
    bin_ = cfg.programa / "herramientas" / "ffmpeg" / "bin"
    assert cfg.ffmpeg == str(bin_ / "ffmpeg.exe") and cfg.ffprobe == str(bin_ / "ffprobe.exe")
    assert (bin_ / "ffmpeg.exe").exists() and (bin_.parent / "LICENSE").exists()
    assert sin_red == [cfg.programa / "navegador"]


def test_montaje_no_repite_lo_que_ya_esta(tmp_path, sin_red, monkeypatch):
    cfg = cfg_de_prueba(tmp_path)
    montaje.instalar(cfg)
    monkeypatch.setattr(comun, "bajar", lambda *a, **k: pytest.fail("ffmpeg ya estaba"))
    montaje.instalar(cfg)
    assert len(sin_red) == 1


def test_chromium_avisa_su_avance_y_va_a_la_carpeta_del_programa(tmp_path, monkeypatch, capsys):
    vistos = {}
    class P:
        def __init__(self, orden, **k):
            vistos.update(orden=orden, **k)
            self.stdout = iter(["Downloading Chromium\n", "|■■      |  20% of 150.5 MiB\n", "|■■■■■■■■| 100% of 150.5 MiB\n"])
        def wait(self):
            return 0
    monkeypatch.setattr(montaje.subprocess, "Popen", P)
    montaje.bajar_chromium(tmp_path / "navegador")
    assert vistos["env"]["PLAYWRIGHT_BROWSERS_PATH"] == str(tmp_path / "navegador")
    assert vistos["orden"][1:] == ["-m", "playwright", "install", "chromium"]
    if sys.platform == "win32":
        assert vistos["creationflags"] & 0x08000000
    salida = capsys.readouterr().out
    assert "descarga 31/158 MB Chromium" in salida and "descarga 158/158 MB Chromium" in salida


@pytest.fixture
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("EXPLICADOR_DATOS", str(tmp_path / "datos"))
    monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(tmp_path / "programa"))
    return tmp_path


def test_entrada_guarda_lo_instalado_sin_pisar_otros_ajustes(entorno, monkeypatch, capsys):
    (entorno / "datos").mkdir()
    (entorno / "datos" / "ajustes.json").write_text(json.dumps({"duracion": "corto"}), "utf-8")
    vistos = []
    def voz(cfg, hf=None):
        vistos.append((cfg.tarjeta, hf)); cfg.hf_home = Path("X:/hf"); print("Motor de voz listo.")
    monkeypatch.setitem(entrada.INSTALAR, "voz", lambda cfg, a: voz(cfg, a.hf))
    assert entrada.main(["voz", "--hf", "X:/hf", "--tarjeta", "amd", "--vram", "16304"]) == 0
    c = cargar()
    assert vistos == [("amd", "X:/hf")] and (c.tarjeta, c.vram_mb, c.hf_home) == ("amd", 16304, Path("X:/hf"))
    assert json.loads((entorno / "datos" / "ajustes.json").read_text("utf-8"))["duracion"] == "corto"
    assert capsys.readouterr().out.strip().splitlines()[-1].endswith("listo.")


def test_entrada_sin_tarjeta_usa_la_detectada(entorno, monkeypatch):
    from app import equipo
    monkeypatch.setattr(equipo, "detectar", lambda p: equipo.Equipo("Windows 11", True, 32768, 99999,
                        [equipo.Tarjeta("amd", "AMD Radeon RX 7900 XTX", 24560, None, None, False)]))
    monkeypatch.setitem(entrada.INSTALAR, "voz", lambda cfg, a: None)
    assert entrada.main(["voz"]) == 0 and (cargar().tarjeta, cargar().vram_mb) == ("amd", 24560)


@pytest.mark.parametrize("error, dice", [
    (RuntimeError("En esa carpeta no están: a."), "En esa carpeta no están: a."),
    (OSError(28, "No space left on device"), "No queda espacio en el disco. Libera espacio y vuelve a darle a Instalar."),
    (ConnectionResetError("x"), "Se cortó la conexión. Vuelve a darle a Instalar: sigue donde quedó."),
    (subprocess.CalledProcessError(2, ["uv"]), "No se pudo instalar un componente de Python. Revisa tu conexión y vuelve a darle a Instalar."),
])
def test_entrada_explica_el_fallo_y_no_guarda(entorno, monkeypatch, capsys, error, dice):
    def falla(cfg, a):
        cfg.voz_lote = 9
        raise error
    monkeypatch.setitem(entrada.INSTALAR, "voz", falla)
    assert entrada.main(["voz", "--tarjeta", "amd", "--vram", "8000"]) == 1
    assert capsys.readouterr().out.strip().splitlines()[-1] == dice
    assert cargar().tarjeta == "nvidia" and cargar().voz_lote == 3


def test_instalar_claude_oculto_y_comprobado(tmp_path, monkeypatch, capsys):
    from app import claude
    vistos = []
    monkeypatch.setattr(entrada.subprocess, "run", lambda o, **k: vistos.append((o, k)) or SimpleNamespace(returncode=0))
    monkeypatch.setattr(claude, "exe_claude", lambda: ["claude"])
    monkeypatch.setattr(claude, "estado", lambda exe, fresco=False: {"instalado": True, "version": "9.9"})
    entrada.instalar_claude(cfg_de_prueba(tmp_path))
    orden, k = vistos[0]
    assert orden[0].lower().endswith("powershell.exe") or orden[0] == "powershell"
    assert "https://claude.ai/install.ps1" in orden[-1]
    if sys.platform == "win32":
        assert k["creationflags"] & 0x08000000
    assert "Claude Code listo." in capsys.readouterr().out


def test_claude_que_no_queda_se_dice(tmp_path, monkeypatch):
    from app import claude
    monkeypatch.setattr(entrada.subprocess, "run", lambda o, **k: SimpleNamespace(returncode=1))
    monkeypatch.setattr(claude, "exe_claude", lambda: None)
    monkeypatch.setattr(claude, "estado", lambda exe, fresco=False: {"instalado": False})
    with pytest.raises(RuntimeError, match="^No se pudo instalar Claude Code. Instálalo desde https://docs.claude.com/"):
        entrada.instalar_claude(cfg_de_prueba(tmp_path))


# --- el disco del programa -----------------------------------------------------------------------------------

def test_descargas_y_temporales_van_en_el_disco_del_programa(entorno, monkeypatch):
    """Quien instala en D: lo hace porque C: está lleno."""
    import os
    import tempfile
    for v in ("TEMP", "TMP"):
        monkeypatch.setenv(v, str(entorno / "otro"))
    monkeypatch.delenv("UV_CACHE_DIR", raising=False)
    monkeypatch.setattr(tempfile, "tempdir", None)
    vistos = {}
    def mirar(cfg, a):
        vistos.update({v: os.environ[v] for v in ("UV_CACHE_DIR", "TEMP", "TMP")}, aqui=tempfile.gettempdir())
        with tempfile.TemporaryDirectory():
            pass
    monkeypatch.setitem(entrada.INSTALAR, "voz", mirar)
    assert entrada.main(["voz", "--tarjeta", "nvidia"]) == 0
    p = entorno / "programa"
    assert vistos == {"UV_CACHE_DIR": str(p / "cache" / "uv"), **dict.fromkeys(("TEMP", "TMP", "aqui"), str(p / "temporal"))}
    assert os.environ["TEMP"] == str(entorno / "otro") and "UV_CACHE_DIR" not in os.environ   # y al terminar, como estaban
    monkeypatch.setenv("UV_CACHE_DIR", str(entorno / "mia"))
    assert entrada.main(["voz", "--tarjeta", "nvidia"]) == 0 and vistos["UV_CACHE_DIR"] == str(entorno / "mia")


@pytest.mark.parametrize("error", [subprocess.CalledProcessError(2, ["uv"]), comun.SinBajar("No se pudo bajar. Revisa tu conexión.")])
def test_con_el_disco_casi_lleno_lo_dice(entorno, monkeypatch, capsys, error):
    from collections import namedtuple
    Uso = namedtuple("Uso", "total used free")
    def falla(cfg, a):
        raise error
    monkeypatch.setitem(entrada.INSTALAR, "voz", falla)
    monkeypatch.setattr(entrada.shutil, "disk_usage", lambda p: Uso(500 * 2**30, 498 * 2**30, 2 * 2**30))
    assert entrada.main(["voz", "--tarjeta", "nvidia"]) == 1
    dice = capsys.readouterr().out.strip().splitlines()[-1]
    assert "Quedan 2 GB libres en" in dice and "Libera espacio" in dice
    monkeypatch.setattr(entrada.shutil, "disk_usage", lambda p: Uso(500 * 2**30, 0, 400 * 2**30))
    assert entrada.main(["voz", "--tarjeta", "nvidia"]) == 1
    assert "Revisa tu conexión" in capsys.readouterr().out.strip().splitlines()[-1]
