import json
import sys
from pathlib import Path

from motor.config import carpeta_datos, carpeta_programa, cargar, guardar


def test_programa_windows(monkeypatch, tmp_path):
    monkeypatch.delenv("EXPLICADOR_PROGRAMA", raising=False)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert carpeta_programa() == tmp_path / "ExplicadorStudio"


def test_programa_mac(monkeypatch):
    monkeypatch.delenv("EXPLICADOR_PROGRAMA", raising=False)
    monkeypatch.setattr(sys, "platform", "darwin")
    assert carpeta_programa() == Path.home() / "Library" / "Application Support" / "ExplicadorStudio"


def test_programa_linux(monkeypatch):
    monkeypatch.delenv("EXPLICADOR_PROGRAMA", raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    assert carpeta_programa() == Path.home() / ".local" / "share" / "explicador-studio"


def test_variables_mandan(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(tmp_path / "p"))
    monkeypatch.setenv("EXPLICADOR_DATOS", str(tmp_path / "d"))
    c = cargar()
    assert c.programa == tmp_path / "p" and c.datos == tmp_path / "d"
    assert c.comfy_dir == tmp_path / "p" / "motores" / "imagen" / "ComfyUI"
    assert c.hf_home == tmp_path / "p" / "modelos" / "hf"
    assert c.comfy_url == "http://127.0.0.1:8189"


def test_python_de_los_motores(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(tmp_path / "p"))
    monkeypatch.setattr(sys, "platform", "win32")
    c = cargar(tmp_path / "d")
    assert c.comfy_python == tmp_path / "p" / "motores" / "imagen" / ".venv" / "Scripts" / "python.exe"
    monkeypatch.setattr(sys, "platform", "linux")
    assert cargar(tmp_path / "d").voz_python == tmp_path / "p" / "motores" / "voz" / ".venv" / "bin" / "python"


def test_datos_por_defecto(monkeypatch):
    monkeypatch.delenv("EXPLICADOR_DATOS", raising=False)
    assert carpeta_datos() == Path.home() / "Videos" / "Explicador Studio"


def test_guardar_y_cargar(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPLICADOR_DATOS", str(tmp_path))
    (tmp_path / "ajustes.json").write_text(json.dumps({"idioma": "es"}), "utf-8")
    c = cargar(); c.voz_lote = 2; c.comfy_args = ["--lowvram"]; guardar(c)
    c2 = cargar()
    assert c2.voz_lote == 2 and c2.comfy_args == ["--lowvram"]
    ajustes = json.loads((tmp_path / "ajustes.json").read_text("utf-8"))
    assert ajustes["motores"]["voz_lote"] == 2 and ajustes["idioma"] == "es"


def test_rutas_guardadas_vuelven_como_path(monkeypatch, tmp_path):
    monkeypatch.setenv("EXPLICADOR_DATOS", str(tmp_path))
    c = cargar(); c.hf_home = tmp_path / "otro hf"; guardar(c)
    assert cargar().hf_home == tmp_path / "otro hf"


def test_niveles_se_guardan_y_recargan(tmp_path):
    from conftest import cfg_de_prueba
    from motor.config import recargar
    cfg = cfg_de_prueba(tmp_path)
    assert (cfg.dibujos_calidad, cfg.voz_modelo, cfg.tarjeta, cfg.fotos_archivo) == ("completa", "grande", "nvidia", True)
    otra = cargar(cfg.datos)
    cfg.voz_modelo, cfg.dibujos_calidad, cfg.vram_mb = "pequena", "liviana", 4096
    guardar(cfg)
    recargar(otra)
    assert (otra.voz_modelo, otra.dibujos_calidad, otra.vram_mb) == ("pequena", "liviana", 4096)


def test_instalado_deduce_la_carpeta(tmp_path, monkeypatch):
    from motor import config
    monkeypatch.delenv("EXPLICADOR_PROGRAMA", raising=False)
    codigo = tmp_path / "Jósé Peña con espacios" / "programa"
    codigo.mkdir(parents=True)
    monkeypatch.setattr(config, "RAIZ_CODIGO", codigo)
    assert config.carpeta_programa() != tmp_path / "Jósé Peña con espacios"
    (codigo / ".instalado").write_text("")
    assert config.carpeta_programa() == tmp_path / "Jósé Peña con espacios"
