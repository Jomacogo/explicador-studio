import json
from pathlib import Path

import pytest

from conftest import cfg_de_prueba
from motor.config import cargar
from motores import comun
from motores.comun import python_de_venv
from motores import perfiles
from motores.voz import instalar as inst
from motores.voz.instalar import INDICE_TORCH, REQUISITOS, REQUISITOS_ROCM, instalar


@pytest.fixture(autouse=True)
def tamanos_de_prueba(monkeypatch):
    """Los modelos de mentira pesan 1000 bytes en lugar de varios GB."""
    reales = perfiles.modelos_voz
    monkeypatch.setattr(perfiles, "modelos_voz", lambda voz: [{**m, "bytes": 1000} for m in reales(voz)])


def _hf_con(hf, voz="grande", tamano=1000):
    for m in perfiles.modelos_voz(voz):
        base = hf / "hub" / ("models--" + m["repo"].replace("/", "--"))
        (base / "snapshots" / m["revision"]).mkdir(parents=True, exist_ok=True)
        (base / "snapshots" / m["revision"] / "model.safetensors").write_bytes(b"x" * tamano)
        (base / "refs").mkdir(exist_ok=True); (base / "refs" / "main").write_text(m["revision"])
    return hf


def test_requisitos_fijan_las_versiones_probadas():
    lineas = [l for l in REQUISITOS.read_text("utf-8").splitlines() if l and not l.startswith("#")]
    assert "qwen-tts==0.1.1" in lineas and "torch==2.11.0+cu128" in lineas and all("==" in l for l in lineas)


def test_instalar_crea_el_entorno_y_usa_los_modelos_que_ya_hay(monkeypatch, tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    ordenes = []
    def uv_falso(*args, cwd=None):
        ordenes.append(args)
        if args[0] == "venv":
            py = python_de_venv(Path(args[-1])); py.parent.mkdir(parents=True); py.write_text("")
    monkeypatch.setattr(comun, "uv", uv_falso)
    monkeypatch.setattr(inst.subprocess, "Popen", lambda *a, **k: pytest.fail("con tu carpeta no se baja nada"))
    _hf_con(tmp_path / "hf viejo")
    instalar(cfg, tmp_path / "hf viejo")
    assert [o[0] for o in ordenes] == ["venv", "pip"] and "--managed-python" in ordenes[0]
    assert str(REQUISITOS) in ordenes[1] and INDICE_TORCH in ordenes[1]
    assert cfg.hf_home == tmp_path / "hf viejo"
    monkeypatch.setenv("EXPLICADOR_DATOS", str(cfg.datos)); monkeypatch.setenv("EXPLICADOR_PROGRAMA", str(cfg.programa))
    assert cargar().hf_home == tmp_path / "hf viejo"
    ordenes.clear()
    instalar(cfg)
    assert ordenes == []


def test_carpeta_de_voz_sin_los_modelos_lo_dice(monkeypatch, tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    monkeypatch.setattr(comun, "uv", lambda *a, **k: pytest.fail("se dice antes de instalar nada"))
    _hf_con(tmp_path / "hf", tamano=10)   # una descarga a medias tampoco vale
    with pytest.raises(RuntimeError, match=r"^En esa carpeta no están: Qwen3-TTS-12Hz-1\.7B-Base, faster-whisper-small\."):
        instalar(cfg, tmp_path / "hf")


def test_voz_amd_usa_requisitos_rocm(monkeypatch, tmp_path):
    cfg = cfg_de_prueba(tmp_path, tarjeta="amd")
    _hf_con(cfg.hf_home)
    ordenes = []
    monkeypatch.setattr(comun, "uv", lambda *a, cwd=None: ordenes.append(tuple(map(str, a))))
    monkeypatch.setattr(comun, "marcar_listo", lambda *a: None)
    instalar(cfg)
    assert str(REQUISITOS_ROCM) in ordenes[-1] and INDICE_TORCH not in ordenes[-1]
    texto = REQUISITOS_ROCM.read_text("utf-8")
    assert "qwen-tts==0.1.1" in texto and "repo.radeon.com/rocm/windows/rocm-rel-7.2.1/torch-" in texto and "+cu128" not in texto


def test_voz_baja_el_modelo_elegido_con_avance(monkeypatch, tmp_path, capsys):
    """Corre el bajador de verdad en otro proceso, con un huggingface_hub de mentira."""
    import sys
    cfg = cfg_de_prueba(tmp_path, voz_modelo="pequena")
    falso = tmp_path / "falso"; falso.mkdir()
    (falso / "huggingface_hub.py").write_text(
        "import os, pathlib, time\n"
        "def snapshot_download(repo, revision=None, **k):\n"
        "    d = pathlib.Path(os.environ['HF_HOME']) / 'hub' / ('models--' + repo.replace('/', '--')) / 'snapshots' / revision\n"
        "    d.mkdir(parents=True); (d / 'model.safetensors').write_bytes(b'x' * 1000); time.sleep(0.4)\n"
        "    return str(d)\n", "utf-8")
    monkeypatch.setenv("PYTHONPATH", str(falso))
    monkeypatch.setattr(comun, "entorno_listo", lambda *a: True)
    monkeypatch.setattr(comun, "python_de_venv", lambda v: Path(sys.executable))
    monkeypatch.setattr(inst, "CADA_S", 0.05)
    monkeypatch.setattr(inst, "MB", 1000)
    instalar(cfg)
    salida = capsys.readouterr().out
    assert perfiles.faltan_voz(cfg) == [] and "descarga 1/2 MB" in salida and "descarga 2/2 MB" in salida
    repos = {d.name for d in (cfg.hf_home / "hub").iterdir()}
    assert repos == {"models--Qwen--Qwen3-TTS-12Hz-0.6B-Base", "models--Systran--faster-whisper-small"}
    ref = cfg.hf_home / "hub" / "models--Qwen--Qwen3-TTS-12Hz-0.6B-Base" / "refs" / "main"
    assert ref.read_text() == perfiles.modelo_voz("pequena")["revision"]   # así se carga sin volver a preguntar a internet


def test_bajador_que_falla_no_dice_listo(monkeypatch, tmp_path, capsys):
    import sys
    cfg = cfg_de_prueba(tmp_path)
    falso = tmp_path / "falso"; falso.mkdir()
    (falso / "huggingface_hub.py").write_text("def snapshot_download(*a, **k):\n    raise OSError('sin red')\n", "utf-8")
    monkeypatch.setenv("PYTHONPATH", str(falso))
    monkeypatch.setattr(comun, "entorno_listo", lambda *a: True)
    monkeypatch.setattr(comun, "python_de_venv", lambda v: Path(sys.executable))
    monkeypatch.setattr(inst, "CADA_S", 0.05)
    with pytest.raises(RuntimeError, match="no se pudieron bajar"):
        instalar(cfg)
    assert "listo." not in capsys.readouterr().out


def test_instalacion_cortada_se_retoma(monkeypatch, tmp_path):
    import subprocess
    cfg = cfg_de_prueba(tmp_path)
    _hf_con(cfg.hf_home)
    ordenes, fallar = [], [True]
    def uv_falso(*args, cwd=None):
        ordenes.append(args[0])
        if args[0] == "venv":
            py = python_de_venv(Path(args[-1])); py.parent.mkdir(parents=True); py.write_text("")
        if args[0] == "pip" and fallar[0]:
            fallar[0] = False
            raise subprocess.CalledProcessError(1, "uv pip install")
    monkeypatch.setattr(comun, "uv", uv_falso)
    with pytest.raises(subprocess.CalledProcessError):
        instalar(cfg)
    ordenes.clear()
    instalar(cfg)
    assert ordenes == ["pip"]
    ordenes.clear()
    instalar(cfg)
    assert ordenes == []
