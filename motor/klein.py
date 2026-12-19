"""FLUX.2 klein 4B en el ComfyUI propio del aplicativo (licencia Apache 2.0): dibujo a partir de un texto + 1-3 fotogramas de estilo.

ComfyUI se arranca solo cuando hay que dibujar y se cierra al terminar: con los modelos cargados ocupa ~8 GB.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

from .config import Config

_propio: subprocess.Popen | None = None  # el ComfyUI que abrió este programa, si lo abrió


def _get(cfg: Config, p: str, timeout: float = 60) -> bytes:
    return urllib.request.urlopen(cfg.comfy_url + p, timeout=timeout).read()


def vivo(cfg: Config) -> bool:
    try:
        _get(cfg, "/system_stats", timeout=5)
        return True
    except Exception:
        return False


def _log(cfg: Config) -> Path:
    return cfg.datos / "registros" / "comfyui.log"


def arrancar(cfg: Config, espera_s: int = 240, intentos: int = 2) -> bool:
    """Devuelve True si lo arrancó este programa (para cerrarlo al terminar solo en ese caso).

    A veces ComfyUI se queda trabado al arrancar (en la prueba real del 17-dic, más de 6 min; a mano arranca en
    ~30 s): si no responde en `espera_s`, se cierra y se arranca otra vez, hasta `intentos` veces.
    """
    if vivo(cfg):
        return False
    if not (Path(cfg.comfy_python).exists() and (Path(cfg.comfy_dir) / "main.py").exists()):
        raise RuntimeError(f"Falta el motor de dibujo ({cfg.comfy_dir}). Instálalo desde Componentes "
                           "o con «python -m motores.imagen.instalar».")
    log = _log(cfg)
    log.parent.mkdir(parents=True, exist_ok=True)
    for k in range(intentos):
        if _un_arranque(cfg, log, espera_s):
            return True
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"\n--- ComfyUI no respondió en {espera_s} s (intento {k + 1} de {intentos}); se cierra ---\n")
    raise RuntimeError(f"ComfyUI no respondió en {espera_s} s, ni volviéndolo a arrancar; mira {log}")


def _un_arranque(cfg: Config, log: Path, espera_s: float) -> bool:
    """Arranca ComfyUI y espera a que responda. False (y lo cierra) si no respondió a tiempo."""
    global _propio
    puerto = str(urlparse(cfg.comfy_url).port or 8189)
    # Por defecto ComfyUI suelta lo que cargó cuando queda poca memoria libre en el PC, y con 16 GB eso es siempre: vuelve a
    # leer el modelo en cada imagen. La caché clásica lo guarda de una imagen a la siguiente (2 opciones: 34 s en vez de 57).
    cache = [] if any(a.startswith("--cache") for a in cfg.comfy_args) else ["--cache-classic"]
    orden = [str(cfg.comfy_python), "-s", str(Path(cfg.comfy_dir) / "main.py"), "--listen", "127.0.0.1", "--port", puerto,
             *cache, *cfg.comfy_args]
    if cfg.vram_tope_gb and cfg.vram_mb and cfg.vram_mb / 1024 > cfg.vram_tope_gb:   # probar niveles bajos en una tarjeta grande
        orden += ["--reserve-vram", f"{cfg.vram_mb / 1024 - cfg.vram_tope_gb:.1f}"]
    # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP: una consola propia y oculta. Sin consola (DETACHED_PROCESS), el
    # python del entorno y cada programa que abre ComfyUI sacaban su propia ventana negra.
    extra = ({"creationflags": 0x08000000 | 0x00000200} if sys.platform == "win32" else {"start_new_session": True})
    # Sin búfer: si hay que cerrarlo trabado, el registro conserva hasta la última línea (dónde se trabó).
    entorno = {**os.environ, "PYTHONUNBUFFERED": "1"}
    with open(log, "ab") as salida:
        _propio = subprocess.Popen(orden, cwd=str(cfg.comfy_dir), stdout=salida, stderr=subprocess.STDOUT,
                                   stdin=subprocess.DEVNULL, env=entorno, **extra)
    limite = time.time() + espera_s
    while time.time() < limite:
        if _propio.poll() is not None:
            _propio = None
            raise RuntimeError(f"ComfyUI se cerró al arrancar; mira {log}")
        if vivo(cfg):
            return True
        time.sleep(0.5)
    _matar()
    return False


def _matar() -> None:
    global _propio
    if _propio is not None:
        _propio.terminate()
        try:
            _propio.wait(timeout=30)
        except subprocess.TimeoutExpired:
            _propio.kill()
        _propio = None


def cerrar(cfg: Config) -> None:
    """Cierra ComfyUI solo si lo abrió este programa; si no, al menos le pide soltar la memoria."""
    if _propio is None:
        liberar(cfg)
        return
    _matar()


def liberar(cfg: Config) -> None:
    """Deja libre la memoria de la tarjeta (la voz y el montaje también la usan)."""
    try:
        r = urllib.request.Request(cfg.comfy_url + "/free", json.dumps({"unload_models": True, "free_memory": True}).encode(),
                                   {"Content-Type": "application/json"})
        urllib.request.urlopen(r, timeout=20).read()
    except Exception:
        pass


def subir(cfg: Config, ruta: Path, nombre: str) -> str:
    b = uuid.uuid4().hex
    cab = (f'--{b}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n--{b}\r\nContent-Disposition: form-data; '
           f'name="image"; filename="{nombre}"\r\nContent-Type: image/png\r\n\r\n').encode()
    r = urllib.request.Request(cfg.comfy_url + "/upload/image", cab + Path(ruta).read_bytes() + f"\r\n--{b}--\r\n".encode(),
                               {"Content-Type": "multipart/form-data; boundary=" + b})
    urllib.request.urlopen(r, timeout=60).read()
    return nombre


COMPLETA = {"unet": "flux-2-klein-4b-fp8.safetensors", "unet_gguf": False,
            "clip": "qwen_3_4b_fp4_flux2.safetensors", "clip_gguf": False, "vae": "flux2-vae.safetensors"}


def flujo(prompt: str, refs: list[str], w: int, h: int, seed: int, pasos: int = 4, modelos: dict | None = None) -> dict:
    """El flujo de ComfyUI de un dibujo. `modelos` sale de perfiles.modelos_flujo (sin él: calidad completa en NVIDIA).
    Los .gguf se cargan con los nodos de ComfyUI-GGUF."""
    m = modelos or COMPLETA
    unet = ({"class_type": "UnetLoaderGGUF", "inputs": {"unet_name": m["unet"]}} if m["unet_gguf"] else
            {"class_type": "UNETLoader", "inputs": {"unet_name": m["unet"], "weight_dtype": "default"}})
    clip = ({"class_type": "CLIPLoaderGGUF", "inputs": {"clip_name": m["clip"], "type": "flux2"}} if m["clip_gguf"] else
            {"class_type": "CLIPLoader", "inputs": {"clip_name": m["clip"], "type": "flux2", "device": "default"}})
    g = {"70": unet, "71": clip,
         "72": {"class_type": "VAELoader", "inputs": {"vae_name": m["vae"]}},
         "74": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["71", 0]}}}
    pos = ["74", 0]
    for i, r in enumerate(refs):
        g[f"r{i}"] = {"class_type": "LoadImage", "inputs": {"image": r}}
        g[f"e{i}"] = {"class_type": "VAEEncode", "inputs": {"pixels": [f"r{i}", 0], "vae": ["72", 0]}}
        g[f"l{i}"] = {"class_type": "ReferenceLatent", "inputs": {"conditioning": pos, "latent": [f"e{i}", 0]}}
        pos = [f"l{i}", 0]
    g.update({"76": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": pos}},
              "63": {"class_type": "CFGGuider", "inputs": {"model": ["70", 0], "positive": pos, "negative": ["76", 0], "cfg": 1}},
              "61": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}},
              "62": {"class_type": "Flux2Scheduler", "inputs": {"steps": pasos, "width": w, "height": h}},
              "66": {"class_type": "EmptyFlux2LatentImage", "inputs": {"width": w, "height": h, "batch_size": 1}},
              "73": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
              "64": {"class_type": "SamplerCustomAdvanced", "inputs": {"noise": ["73", 0], "guider": ["63", 0], "sampler": ["61", 0],
                                                                       "sigmas": ["62", 0], "latent_image": ["66", 0]}},
              "65": {"class_type": "VAEDecode", "inputs": {"samples": ["64", 0], "vae": ["72", 0]}},
              "9": {"class_type": "SaveImage", "inputs": {"images": ["65", 0], "filename_prefix": "explicador"}}})
    return g


def dibujar(cfg: Config, prompt: str, refs: list[str], destino: Path, w: int, h: int, seed: int) -> None:
    from motores import perfiles
    g = flujo(prompt, refs, w, h, seed, modelos=perfiles.modelos_flujo(cfg.dibujos_calidad, cfg.tarjeta))
    r = urllib.request.Request(cfg.comfy_url + "/prompt", json.dumps({"prompt": g}).encode(), {"Content-Type": "application/json"})
    try:
        pid = json.loads(urllib.request.urlopen(r, timeout=60).read())["prompt_id"]
    except urllib.error.HTTPError as e:
        raise RuntimeError("ComfyUI rechazó el dibujo: " + e.read().decode()[:800])
    for _ in range(1500):
        h_ = json.loads(_get(cfg, "/history/" + pid))
        if pid in h_:
            if h_[pid]["status"].get("status_str") == "error":
                raise RuntimeError("ComfyUI falló: " + str(h_[pid]["status"])[:800])
            im = next(i for o in h_[pid]["outputs"].values() for i in o.get("images", []))
            q = urllib.parse.urlencode({k: im[k] for k in ("filename", "subfolder", "type")})
            tmp = Path(destino).with_suffix(".tmp")
            tmp.write_bytes(_get(cfg, "/view?" + q))
            tmp.replace(destino)
            return
        time.sleep(0.4)
    raise TimeoutError(f"ComfyUI tardó demasiado en {destino}")
