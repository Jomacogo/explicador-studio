"""Niveles de dibujo y de voz (motores/perfiles.json)."""
from conftest import cfg_de_prueba
from motores import perfiles


def test_completa_nvidia_usa_los_archivos_de_hoy():
    m = perfiles.modelos_flujo("completa", "nvidia")
    assert m == {"unet": "flux-2-klein-4b-fp8.safetensors", "unet_gguf": False,
                 "clip": "qwen_3_4b_fp4_flux2.safetensors", "clip_gguf": False, "vae": "flux2-vae.safetensors"}
    assert not perfiles.usa_gguf("completa", "nvidia")


def test_amd_y_niveles_bajos_usan_gguf():
    assert perfiles.usa_gguf("completa", "amd") and perfiles.modelos_flujo("completa", "amd")["unet"].endswith(".gguf")
    for n in ("media", "liviana"):
        assert perfiles.usa_gguf(n, "nvidia") and perfiles.modelos_flujo(n, "nvidia")["unet_gguf"]


def test_cada_archivo_tiene_url_tamano_y_suma():
    for n in perfiles.NIVELES:
        for t in ("nvidia", "amd"):
            archivos = perfiles.archivos_dibujo(n, t)
            assert {a["carpeta"] for a in archivos} == {"diffusion_models", "text_encoders", "vae"}
            for a in archivos:
                assert a["url"].startswith("https://huggingface.co/") and a["bytes"] > 10**7 and len(a["sha256"]) == 64
                assert a["url"].endswith("/" + a["nombre"]) or a["nombre"] in a["url"]


def test_liviana_un_candidato_y_tope():
    assert perfiles.semillas("liviana") == (11,) and perfiles.tope_dibujos("liviana") == 15
    assert perfiles.semillas("completa") == (11, 12) and perfiles.tope_dibujos("media") is None


def test_voces():
    assert perfiles.repo_voz("grande") == "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
    assert perfiles.repo_voz("pequena") == "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
    assert [x["repo"] for x in perfiles.voz_extra()] == ["Systran/faster-whisper-small"]


def test_nivel_desconocido_no_pasa():
    import pytest
    with pytest.raises(ValueError):
        perfiles.archivos_dibujo("enorme", "nvidia")


def test_whisper_va_al_procesador_con_voz_pequena_o_amd(tmp_path):
    assert perfiles.whisper(cfg_de_prueba(tmp_path))["dispositivo"] == "cuda"
    assert perfiles.whisper(cfg_de_prueba(tmp_path, voz_modelo="pequena")) == {"modelo": "small", "dispositivo": "cpu", "tipo": "int8"}
    assert perfiles.whisper(cfg_de_prueba(tmp_path, tarjeta="amd"))["dispositivo"] == "cpu"
    propio = {"modelo": "medium", "dispositivo": "cuda", "tipo": "float16"}
    assert perfiles.whisper(cfg_de_prueba(tmp_path, voz_modelo="pequena", whisper=propio)) == propio


def test_faltan_dibujo_dice_que_archivos_no_estan(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    falta = perfiles.faltan_dibujo(cfg, [tmp_path / "models"])
    assert "flux-2-klein-4b-fp8.safetensors" in falta and len(falta) == 3
    for a in perfiles.archivos_dibujo("completa", "nvidia"):
        (tmp_path / "models" / a["carpeta"]).mkdir(parents=True, exist_ok=True)
        (tmp_path / "models" / a["carpeta"] / a["nombre"]).write_bytes(b"x")
    assert perfiles.faltan_dibujo(cfg, [tmp_path / "otra", tmp_path / "models"]) == []
    assert perfiles.faltan_dibujo(cfg_de_prueba(tmp_path, dibujos_calidad="media"), [tmp_path / "models"])
