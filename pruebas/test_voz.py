import dataclasses
import json
import shutil
import subprocess

import pytest

from conftest import RAIZ, cfg_de_prueba, sintetizar_falso, tono_wav
from motor import klein, voz
from motor.voz import Voz, _parrafos, resolver_voz, voz_parrafos

ESC = [{"t": "Hola mundo."}, {"t": "Esto es una prueba larga."}, {"t": "Fin.", "cap": "Final"}]


@pytest.fixture
def cfg(tmp_path):
    return cfg_de_prueba(tmp_path)


@pytest.fixture
def una_voz(tmp_path):
    return Voz("doc", tono_wav(tmp_path / "ref" / "doc.wav", 1.0), "hola")


def test_parrafos_cortan_en_capitulo():
    assert _parrafos(ESC) == [[0, 1], [2]]


def test_voz_parrafos_recorta_pausas(tmp_path, monkeypatch, cfg, una_voz):
    monkeypatch.setattr(voz, "sintetizar", sintetizar_falso)
    tl = voz_parrafos(ESC, tmp_path / "v", una_voz, cfg)
    assert [e["i"] for e in tl] == [0, 1, 2] and tl[0]["s"] == 0.0
    assert all(a["e"] == b["s"] for a, b in zip(tl, tl[1:]))
    hueco = tl[1]["palabras"][0]["s"] - tl[0]["palabras"][-1]["e"]
    assert hueco < 0.36 + 0.1
    assert (tmp_path / "v" / "voz.wav").exists()


def test_segunda_vez_no_sintetiza(tmp_path, monkeypatch, cfg, una_voz):
    monkeypatch.setattr(voz, "sintetizar", sintetizar_falso)
    voz_parrafos(ESC, tmp_path / "v", una_voz, cfg)
    monkeypatch.setattr(voz, "sintetizar", lambda *a, **k: pytest.fail("no debía sintetizar"))
    assert len(voz_parrafos(ESC, tmp_path / "v", una_voz, cfg)) == 3


def test_otra_grabacion_de_referencia_rehace_la_voz(tmp_path, monkeypatch, cfg, una_voz):
    monkeypatch.setattr(voz, "sintetizar", sintetizar_falso)
    voz_parrafos(ESC, tmp_path / "v", una_voz, cfg)
    tono_wav(una_voz.audio, 2.0)
    llamadas = []
    monkeypatch.setattr(voz, "sintetizar", lambda *a, **k: (llamadas.append(1), sintetizar_falso(*a, **k))[1])
    voz_parrafos(ESC, tmp_path / "v", una_voz, cfg)
    assert llamadas == [1]


def test_carpeta_con_espacios_y_tildes(tmp_path, monkeypatch, cfg, una_voz):
    monkeypatch.setattr(voz, "sintetizar", sintetizar_falso)
    assert voz_parrafos(ESC, tmp_path / "Mis vídeos ñ" / "v", una_voz, cfg)[-1]["e"] > 0


def test_resolver_voz_prefiere_la_de_la_persona(tmp_path):
    cfg = cfg_de_prueba(tmp_path); estilo = tmp_path / "estilo"
    for d, n in [(cfg.datos / "voces" / "doc", "ref"), (estilo / "voz", "doc")]:
        tono_wav(d / f"{n}.wav", 1.0); (d / f"{n}.txt").write_text("hola", "utf-8")
    assert resolver_voz("doc", estilo, cfg).audio == cfg.datos / "voces" / "doc" / "ref.wav"
    shutil.rmtree(cfg.datos / "voces")
    v = resolver_voz("doc", estilo, cfg)
    assert v.audio == estilo / "voz" / "doc.wav" and v.texto == "hola"
    with pytest.raises(FileNotFoundError, match="«nadie»"):
        resolver_voz("nadie", estilo, cfg)


def test_sintetizar_manda_el_trabajo_completo(tmp_path, monkeypatch, una_voz):
    py = tmp_path / "py.exe"; py.write_text("")
    cfg = cfg_de_prueba(tmp_path, voz_python=py, voz_lote=2)
    vistos = {}
    monkeypatch.setattr(klein, "liberar", lambda c: vistos.setdefault("liberar", True))
    def correr(orden, env=None, **k):
        vistos["trabajo"] = json.loads(open(orden[-1], encoding="utf-8").read()); vistos["env"] = env; vistos["orden"] = orden
        for it in vistos["trabajo"]["items"]:
            tono_wav(__import__("pathlib").Path(it["wav"]), 0.5)
            open(it["wav"] + ".json", "w", encoding="utf-8").write(json.dumps(
                {"texto": it["texto"], "voz": "doc", "ref": una_voz.huella, "pal": [], "ok": True}))
        return subprocess.CompletedProcess(orden, 0)
    monkeypatch.setattr(voz.subprocess, "run", correr)
    items = [{"texto": "Hola.", "wav": str(tmp_path / "a.wav")}]
    voz.sintetizar(items, una_voz, tmp_path, cfg, idioma="en")
    t = vistos["trabajo"]
    assert set(t) == {"voz", "ref_audio", "ref_texto", "ref", "idioma", "items", "hf_home", "whisper", "lote",
                      "repo", "vram_tope_gb"}
    assert t["repo"] == "Qwen/Qwen3-TTS-12Hz-1.7B-Base" and t["whisper"]["dispositivo"] == "cuda" and t["vram_tope_gb"] is None
    assert t["idioma"] == "en" and t["ref_audio"] == str(una_voz.audio) and t["ref_texto"] == "hola" and t["lote"] == 2
    assert vistos["env"]["QWEN_LOTE"] == "2" and vistos["liberar"]
    assert vistos["orden"][-2] == str(RAIZ / "motores" / "voz" / "sintetizar_qwen.py")
    monkeypatch.setattr(voz.subprocess, "run", lambda *a, **k: pytest.fail("ya estaba hecho"))
    voz.sintetizar(items, una_voz, tmp_path, cfg, idioma="en")


def test_trabajo_lleva_el_modelo_y_whisper_del_nivel(tmp_path, monkeypatch, una_voz):
    py = tmp_path / "py.exe"; py.write_text("")
    cfg = cfg_de_prueba(tmp_path, voz_python=py, voz_modelo="pequena", vram_tope_gb=4.0)
    monkeypatch.setattr(klein, "liberar", lambda c: None)
    vistos = []
    def correr(orden, env=None, **k):
        vistos.append(json.loads(open(orden[-1], encoding="utf-8").read()))
        return subprocess.CompletedProcess(orden, 1)
    monkeypatch.setattr(voz.subprocess, "run", correr)
    with pytest.raises(RuntimeError, match="código 1"):
        voz.sintetizar([{"texto": "Hola.", "wav": str(tmp_path / "a.wav")}], dataclasses.replace(una_voz, modelo="pequena"), tmp_path, cfg)
    assert vistos[0]["repo"] == "Qwen/Qwen3-TTS-12Hz-0.6B-Base"
    assert vistos[0]["whisper"] == {"modelo": "small", "dispositivo": "cpu", "tipo": "int8"}
    assert vistos[0]["vram_tope_gb"] == 4.0


@pytest.mark.parametrize("completo, whisper, esperado", [(True, None, "1"), (False, None, None),
                                                        (True, {"modelo": "medium", "dispositivo": "cpu", "tipo": "int8"}, None)])
def test_con_los_modelos_en_el_pc_la_voz_no_usa_internet(tmp_path, monkeypatch, una_voz, completo, whisper, esperado):
    from motores import perfiles
    py = tmp_path / "py.exe"; py.write_text("")
    cfg = cfg_de_prueba(tmp_path, voz_python=py, **({"whisper": whisper} if whisper else {}))
    reales = perfiles.modelos_voz
    monkeypatch.setattr(perfiles, "modelos_voz", lambda v: [{**m, "bytes": 1000} for m in reales(v)])
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    for m in perfiles.modelos_voz("grande"):
        base = perfiles.carpeta_hf(cfg.hf_home, m["repo"])
        (base / "snapshots" / "abc").mkdir(parents=True); (base / "refs").mkdir()
        (base / "snapshots" / "abc" / "model.bin").write_bytes(b"x" * (1000 if completo else 10))
        (base / "refs" / "main").write_text("abc")
    monkeypatch.setattr(klein, "liberar", lambda c: None)
    vistos = []
    monkeypatch.setattr(voz.subprocess, "run", lambda o, env=None, **k: vistos.append(env) or subprocess.CompletedProcess(o, 1))
    with pytest.raises(RuntimeError):
        voz.sintetizar([{"texto": "Hola.", "wav": str(tmp_path / "a.wav")}], una_voz, tmp_path, cfg)
    assert vistos[0].get("HF_HUB_OFFLINE") == esperado


def test_huella_grande_no_cambia_y_pequena_si(tmp_path):
    estilo = tmp_path / "estilo"
    (estilo / "voz").mkdir(parents=True)
    (estilo / "voz" / "doc.wav").write_bytes(b"una grabacion"); (estilo / "voz" / "doc.txt").write_text("hola", "utf-8")
    grande = resolver_voz("doc", estilo, cfg_de_prueba(tmp_path)).huella
    pequena = resolver_voz("doc", estilo, cfg_de_prueba(tmp_path, voz_modelo="pequena")).huella
    assert grande == "5a42db6497ce"   # la que daba antes de haber dos modelos: los videos ya hechos no se rehacen
    assert pequena != grande and pequena.startswith(grande)


def test_cambiar_de_modelo_rehace_la_voz(tmp_path, monkeypatch, cfg, una_voz):
    from dataclasses import replace
    monkeypatch.setattr(voz, "sintetizar", sintetizar_falso)
    voz_parrafos(ESC, tmp_path / "v", una_voz, cfg)
    llamadas = []
    monkeypatch.setattr(voz, "sintetizar", lambda *a, **k: (llamadas.append(1), sintetizar_falso(*a, **k))[1])
    voz_parrafos(ESC, tmp_path / "v", replace(una_voz, modelo="pequena"), cfg)
    assert llamadas == [1]


@pytest.mark.parametrize("tope, esperado", [(4.0, [0.5]), (16.0, [1.0]), (None, [])])
def test_tope_de_memoria_de_la_voz(monkeypatch, tope, esperado):
    from types import SimpleNamespace
    from motores.voz import sintetizar_qwen
    fracciones = []
    cuda = SimpleNamespace(get_device_properties=lambda n: SimpleNamespace(total_memory=8 * 2**30),
                           set_per_process_memory_fraction=fracciones.append)
    monkeypatch.setattr(sintetizar_qwen, "torch", SimpleNamespace(cuda=cuda), raising=False)
    sintetizar_qwen.limitar_memoria(tope)
    assert fracciones == esperado


def test_sin_motor_de_voz_se_explica(tmp_path, una_voz):
    cfg = cfg_de_prueba(tmp_path)
    with pytest.raises(RuntimeError, match="motor de voz"):
        voz.sintetizar([{"texto": "Hola.", "wav": str(tmp_path / "a.wav")}], una_voz, tmp_path, cfg)


def test_numeros_en_el_idioma_del_video():
    from motores.voz.sintetizar_qwen import IDIOMAS, palabras_norm
    assert [p for p, _ in palabras_norm("Tenía 3 casas")] == ["tenia", "tres", "casas"]
    assert "three" in [p for p, _ in palabras_norm("Had 3 houses", "en")]
    assert IDIOMAS["es"] == "Spanish" and IDIOMAS["pt"] == "Portuguese"


@pytest.mark.gpu
def test_voz_real(tmp_path):
    from motor.config import cargar
    from motor.estilo import REPO_ESTILOS
    cfg = cargar()
    v = resolver_voz("fronteras_documental", REPO_ESTILOS / "fronteras", cfg)
    tl = voz_parrafos([{"t": "En mil cuatrocientos cincuenta y tres, setenta barcos cruzaron una colina."}], tmp_path, v, cfg)
    assert 3 < tl[-1]["e"] < 9 and len(tl[0]["palabras"]) == 11


def test_cargar_la_voz_no_le_pregunta_nada_a_hugging_face(monkeypatch):
    """transformers 4.57 consulta huggingface.co al cargar el tokenizador, aunque los modelos estén en el PC: sin internet se cae."""
    import sys
    import types
    from motores.voz import sintetizar_qwen as sq
    hf = types.ModuleType("huggingface_hub")

    def model_info(repo):
        raise OSError("Cannot reach https://huggingface.co: offline mode is enabled")
    hf.model_info = model_info
    monkeypatch.setitem(sys.modules, "huggingface_hub", hf)

    class Modelo:
        @staticmethod
        def from_pretrained(repo, **k):
            from huggingface_hub import model_info
            return repo, model_info(repo).tags
    monkeypatch.setattr(sq, "Qwen3TTSModel", Modelo, raising=False)
    monkeypatch.setattr(sq, "torch", types.SimpleNamespace(bfloat16=None), raising=False)
    assert sq.cargar("Qwen/Qwen3-TTS") == ("Qwen/Qwen3-TTS", None)
