import json
import sys
import time

import pytest

from conftest import FALSOS, cfg_de_prueba, puerto_libre
from motor import klein
from motor.klein import arrancar, dibujar, flujo, vivo


def test_flujo_con_dos_referencias():
    g = flujo("a cat", ["r1.png", "r2.png"], 1600, 912, 11)
    assert g["70"]["inputs"]["unet_name"] == "flux-2-klein-4b-fp8.safetensors"
    assert g["l1"]["inputs"]["conditioning"] == ["l0", 0] and g["63"]["inputs"]["positive"] == ["l1", 0]
    assert g["73"]["inputs"]["noise_seed"] == 11 and g["66"]["inputs"]["width"] == 1600


def test_dibujar_con_comfy_falso(comfy_falso, tmp_path):
    dibujar(comfy_falso.cfg, "x", [], tmp_path / "a.png", 64, 64, 1)
    assert (tmp_path / "a.png").read_bytes() == comfy_falso.png


def test_error_de_comfy_se_explica(comfy_falso, tmp_path):
    comfy_falso.falla = True
    with pytest.raises(RuntimeError, match="ComfyUI falló"):
        dibujar(comfy_falso.cfg, "x", [], tmp_path / "a.png", 64, 64, 1)
    assert not (tmp_path / "a.png").exists()


def test_vivo_usa_la_url_de_la_config(comfy_falso, tmp_path):
    assert vivo(comfy_falso.cfg)
    assert not vivo(cfg_de_prueba(tmp_path, comfy_url=f"http://127.0.0.1:{puerto_libre()}"))


def test_si_ya_esta_vivo_no_arranca_otro(comfy_falso):
    assert arrancar(comfy_falso.cfg) is False


def test_arrancar_que_muere_avisa_rapido(tmp_path):
    cfg = cfg_de_prueba(tmp_path, comfy_python=sys.executable, comfy_dir=FALSOS / "comfy_muere",
                        comfy_url=f"http://127.0.0.1:{puerto_libre()}")
    t = time.time()
    with pytest.raises(RuntimeError, match="ComfyUI se cerró al arrancar"):
        arrancar(cfg, espera_s=20)
    assert time.time() - t < 10
    assert (cfg.datos / "registros" / "comfyui.log").exists()


def test_arrancar_que_no_responde_se_corta(tmp_path):
    cfg = cfg_de_prueba(tmp_path, comfy_python=sys.executable, comfy_dir=FALSOS / "comfy_lento",
                        comfy_url=f"http://127.0.0.1:{puerto_libre()}")
    with pytest.raises(RuntimeError, match="no respondió en 2 s"):
        arrancar(cfg, espera_s=2)
    assert klein._propio is None


def test_arrancar_trabado_lo_intenta_otra_vez(tmp_path, monkeypatch):
    monkeypatch.setenv("COMFY_FALSO_MARCA", str(tmp_path / "marca"))
    cfg = cfg_de_prueba(tmp_path, comfy_python=sys.executable, comfy_dir=FALSOS / "comfy_traba_una_vez",
                        comfy_url=f"http://127.0.0.1:{puerto_libre()}")
    try:
        assert arrancar(cfg, espera_s=3) is True
        assert vivo(cfg)
    finally:
        klein.cerrar(cfg)
    log = (cfg.datos / "registros" / "comfyui.log").read_text("utf-8", "replace")
    assert log.count("cargando nodos") == 2  # la salida va sin búfer: queda lo último antes de trabarse
    assert "no respondió en 3 s" in log  # el registro dice que se volvió a arrancar


@pytest.mark.skipif(sys.platform != "win32", reason="ventanas de consola de Windows")
def test_comfy_no_saca_ventanas_negras(tmp_path, monkeypatch):
    marca = tmp_path / "consola.json"
    monkeypatch.setenv("COMFY_FALSO_MARCA", str(marca))
    cfg = cfg_de_prueba(tmp_path, comfy_python=sys.executable, comfy_dir=FALSOS / "comfy_consola",
                        comfy_url=f"http://127.0.0.1:{puerto_libre()}")
    try:
        assert arrancar(cfg, espera_s=20) is True
    finally:
        klein.cerrar(cfg)
    # Con consola propia pero oculta: lo que ComfyUI abra (git, nvidia-smi…) la hereda en vez de abrir ventanas.
    assert json.loads(marca.read_text("utf-8")) == {"consola": True, "visible": False}


def test_sin_motor_de_dibujo_se_explica(tmp_path):
    cfg = cfg_de_prueba(tmp_path, comfy_url=f"http://127.0.0.1:{puerto_libre()}")
    with pytest.raises(RuntimeError, match="motor de dibujo"):
        arrancar(cfg)


def test_flujo_gguf_usa_los_cargadores_gguf():
    g = flujo("a cat", [], 512, 512, 1, modelos={"unet": "k-Q5_K_M.gguf", "unet_gguf": True,
                                                 "clip": "q-Q4_K_M.gguf", "clip_gguf": True, "vae": "flux2-vae.safetensors"})
    assert g["70"] == {"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": "k-Q5_K_M.gguf"}}
    assert g["71"] == {"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": "q-Q4_K_M.gguf", "type": "flux2"}}
    assert g["72"]["inputs"]["vae_name"] == "flux2-vae.safetensors"


def test_flujo_sin_modelos_igual_que_antes():
    g = flujo("a cat", [], 512, 512, 1)
    assert g["70"]["inputs"]["unet_name"] == "flux-2-klein-4b-fp8.safetensors" and g["70"]["class_type"] == "UNETLoader"
    assert g["71"]["class_type"] == "CLIPLoader"


def test_dibujar_usa_los_modelos_del_nivel(monkeypatch, tmp_path):
    vistos = []
    monkeypatch.setattr(klein, "flujo", lambda *a, **k: vistos.append(k.get("modelos")) or (_ for _ in ()).throw(RuntimeError("alto")))
    with pytest.raises(RuntimeError, match="alto"):
        dibujar(cfg_de_prueba(tmp_path, dibujos_calidad="liviana"), "a cat", [], tmp_path / "x.png", 512, 512, 1)
    assert vistos[0]["unet"] == "flux-2-klein-4b-Q3_K_M.gguf"


def _orden_de_arranque(monkeypatch, cfg, tmp_path):
    vistos = []

    class _Muerto:
        def __init__(self, orden, **k):
            vistos.append(orden)

        def poll(self):
            return 1
    monkeypatch.setattr(klein.subprocess, "Popen", _Muerto)
    with pytest.raises(RuntimeError):
        klein._un_arranque(cfg, tmp_path / "comfy.log", 1)
    return vistos[0]


def test_tope_de_memoria_reserva_el_resto(monkeypatch, tmp_path):
    orden = _orden_de_arranque(monkeypatch, cfg_de_prueba(tmp_path, vram_mb=8188, vram_tope_gb=6), tmp_path)
    i = orden.index("--reserve-vram")
    assert float(orden[i + 1]) == pytest.approx(8188 / 1024 - 6, abs=0.05)


def test_sin_tope_no_reserva(monkeypatch, tmp_path):
    assert "--reserve-vram" not in _orden_de_arranque(monkeypatch, cfg_de_prueba(tmp_path, vram_mb=8188), tmp_path)


@pytest.mark.parametrize("propios, esperado", [([], ["--cache-classic"]), (["--lowvram"], ["--cache-classic", "--lowvram"]),
                                               (["--cache-none"], ["--cache-none"])])
def test_comfy_conserva_lo_que_ya_cargo(tmp_path, monkeypatch, propios, esperado):
    """Con 16 GB de RAM, ComfyUI suelta su caché y vuelve a leer el modelo en cada imagen (28 s en vez de 9 s la segunda opción)."""
    ordenes = []

    def popen(orden, **k):
        ordenes.append(orden)
        raise OSError("hasta aquí")
    monkeypatch.setattr(klein.subprocess, "Popen", popen)
    cfg = cfg_de_prueba(tmp_path, comfy_python=sys.executable, comfy_dir=FALSOS / "comfy_muere", comfy_args=propios)
    with pytest.raises(OSError):
        klein._un_arranque(cfg, tmp_path / "c.log", 1)
    assert ordenes[0][ordenes[0].index("--port") + 2:] == esperado
