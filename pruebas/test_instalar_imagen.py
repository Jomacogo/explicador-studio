import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from conftest import cfg_de_prueba, puerto_libre
from motor import disco
from motores import comun, perfiles
from motores.comun import bajar, python_de_venv
from motores.imagen import instalar as inst
from motores.imagen.instalar import carpetas_modelos, extra_model_paths, instalar

CONTENIDO = bytes(range(256)) * 400


@pytest.fixture
def servidor():
    puerto, vistos = puerto_libre(), {"range": [], "con_range": True}

    class M(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            r = self.headers.get("Range")
            vistos["range"].append(r)
            if r and vistos["con_range"]:
                a = int(r.split("=")[1].rstrip("-"))
                self.send_response(206); cuerpo = CONTENIDO[a:]
            else:
                self.send_response(200); cuerpo = CONTENIDO
            self.send_header("Content-Length", str(len(cuerpo))); self.end_headers(); self.wfile.write(cuerpo)

    srv = ThreadingHTTPServer(("127.0.0.1", puerto), M)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{puerto}/f.bin", vistos
    srv.shutdown()


def test_extra_model_paths_lleva_las_dos_carpetas(tmp_path):
    y = yaml.safe_load(extra_model_paths([tmp_path / "propios", tmp_path / "models"]))
    assert [Path(e["base_path"]) for e in y.values()] == [tmp_path / "propios", tmp_path / "models"]
    for e in y.values():
        assert e["diffusion_models"] == "diffusion_models" and e["text_encoders"] == "text_encoders" and e["vae"] == "vae"


def test_python_de_venv(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    assert python_de_venv(tmp_path) == tmp_path / "Scripts" / "python.exe"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert python_de_venv(tmp_path) == tmp_path / "bin" / "python"


def test_bajar_reanuda_lo_que_quedo_a_medias(servidor, tmp_path):
    url, vistos = servidor
    destino = tmp_path / "Mis vídeos" / "f.bin"; destino.parent.mkdir()
    destino.with_name("f.bin.parcial").write_bytes(CONTENIDO[:1000])
    assert bajar(url, destino) == destino and destino.read_bytes() == CONTENIDO
    assert vistos["range"] == ["bytes=1000-"] and not destino.with_name("f.bin.parcial").exists()


def test_bajar_servidor_sin_saltos_empieza_de_cero(servidor, tmp_path):
    url, vistos = servidor
    vistos["con_range"] = False
    destino = tmp_path / "f.bin"; destino.with_name("f.bin.parcial").write_bytes(b"basura")
    bajar(url, destino)
    assert destino.read_bytes() == CONTENIDO


def test_bajar_no_repite_lo_hecho(servidor, tmp_path):
    url, vistos = servidor
    (tmp_path / "f.bin").write_bytes(b"ya")
    bajar(url, tmp_path / "f.bin")
    assert vistos["range"] == []


def test_sin_uv_se_explica(monkeypatch, tmp_path):
    monkeypatch.delenv("EXPLICADOR_UV", raising=False)
    monkeypatch.setattr(comun.Path, "home", lambda: tmp_path)
    monkeypatch.setattr(comun.shutil, "which", lambda n: None)
    with pytest.raises(RuntimeError, match="uv"):
        comun.uv("--version")


def _zip_falso(url, destino, sha256=None, bytes_=None, nombre=None):
    """Baja de mentira: los zips llevan lo justo y los modelos quedan con un byte."""
    destino = Path(destino)
    destino.parent.mkdir(parents=True, exist_ok=True)
    if "ComfyUI-GGUF" in url:
        with zipfile.ZipFile(destino, "w") as z:
            z.writestr("ComfyUI-GGUF-abc/nodes.py", "NODE_CLASS_MAPPINGS = {}")
            z.writestr("ComfyUI-GGUF-abc/__init__.py", "")
    elif url.endswith(".zip"):
        with zipfile.ZipFile(destino, "w") as z:
            z.writestr("ComfyUI-0.43.0/main.py", "print('hola')")
            z.writestr("ComfyUI-0.43.0/requirements.txt", "aiohttp\n")
    else:
        destino.write_bytes(b"x")
    return destino


def _modelos_de(nivel, tarjeta, carpeta):
    for a in perfiles.archivos_dibujo(nivel, tarjeta):
        f = carpeta / a["carpeta"] / a["nombre"]
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b"x")
    return carpeta


@pytest.fixture
def de_mentira(monkeypatch):
    """Cambia las descargas y uv por otras de mentira que anotan lo que se les pide."""
    ordenes, bajadas = [], []

    def uv_falso(*args, cwd=None):
        ordenes.append(tuple(map(str, args)))
        if args[0] == "venv":
            py = python_de_venv(Path(args[-1])); py.parent.mkdir(parents=True, exist_ok=True); py.write_text("")

    def bajar_falso(url, destino, **k):
        bajadas.append((url, Path(destino), k))
        return _zip_falso(url, destino, **k)
    monkeypatch.setattr(comun, "bajar", bajar_falso); monkeypatch.setattr(comun, "uv", uv_falso)
    return ordenes, bajadas


def test_instalar_baja_crea_entorno_y_usa_los_modelos(monkeypatch, tmp_path, de_mentira):
    cfg = cfg_de_prueba(tmp_path)
    ordenes, bajadas = de_mentira
    mios = _modelos_de("completa", "nvidia", tmp_path / "models")
    instalar(cfg, mios)
    assert (cfg.comfy_dir / "main.py").exists()
    assert carpetas_modelos(cfg) == [cfg.programa / "modelos" / "comfy", mios]
    assert len(bajadas) == 1   # solo ComfyUI: con la carpeta que ya tenías no se baja ningún modelo
    assert [o[0] for o in ordenes] == ["venv", "pip", "pip"] and "--managed-python" in ordenes[0]
    assert "torch==2.11.0" in ordenes[1] and inst.INDICE_TORCH in ordenes[1]
    assert ordenes[2][-1] == str(cfg.comfy_dir / "requirements.txt")
    ordenes.clear()
    monkeypatch.setattr(comun, "bajar", lambda *a, **k: pytest.fail("no debía bajar otra vez"))
    instalar(cfg, mios)
    instalar(cfg)   # sin volver a decir la carpeta: se acuerda de ella
    assert ordenes == [] and carpetas_modelos(cfg)[1] == mios


def test_completa_nvidia_baja_los_tres_archivos(tmp_path, de_mentira):
    cfg = cfg_de_prueba(tmp_path)
    ordenes, bajadas = de_mentira
    instalar(cfg)
    esperados = {a["url"]: (cfg.programa / "modelos" / "comfy" / a["carpeta"] / a["nombre"], a["sha256"], a["bytes"])
                 for a in perfiles.archivos_dibujo("completa", "nvidia")}
    pedidos = {u: (d, k["sha256"], k["bytes_"]) for u, d, k in bajadas if u in esperados}
    assert pedidos == esperados and len(bajadas) == 4
    assert not (cfg.comfy_dir / "custom_nodes" / "ComfyUI-GGUF").exists()


def test_cambiar_de_nivel_baja_solo_lo_que_falta(tmp_path, de_mentira):
    cfg = cfg_de_prueba(tmp_path)
    ordenes, bajadas = de_mentira
    instalar(cfg); bajadas.clear(); ordenes.clear()
    cfg.dibujos_calidad = "media"
    instalar(cfg)
    nombres = [d.name for u, d, k in bajadas]
    assert "flux-2-klein-4b-Q5_K_M.gguf" in nombres and "Qwen3-4B-Q4_K_M.gguf" in nombres
    assert "flux2-vae.safetensors" not in nombres and len(bajadas) == 3   # dos modelos y el nodo GGUF
    assert (cfg.comfy_dir / "custom_nodes" / "ComfyUI-GGUF" / "nodes.py").exists()
    assert ordenes == [("pip", "install", "--python", str(cfg.comfy_python), *perfiles.nodo_gguf()["requisitos"])]
    bajadas.clear(); ordenes.clear()
    instalar(cfg)
    assert bajadas == [] and ordenes == []


def test_amd_instala_torch_rocm_y_nodo_gguf(tmp_path, de_mentira):
    cfg = cfg_de_prueba(tmp_path, tarjeta="amd")
    ordenes, bajadas = de_mentira
    instalar(cfg)
    assert any(str(inst.REQUISITOS_ROCM) in o for o in ordenes) and not any(inst.INDICE_TORCH in o for o in ordenes)
    assert (cfg.comfy_dir / "custom_nodes" / "ComfyUI-GGUF" / "nodes.py").exists()
    assert "--python" in ordenes[0] and "3.12" in ordenes[0]   # AMD solo publica ruedas para 3.12


def test_con_modelos_propios_sin_los_archivos_dice_cuales_faltan(tmp_path, de_mentira):
    cfg = cfg_de_prueba(tmp_path)
    ordenes, bajadas = de_mentira
    mios = _modelos_de("completa", "nvidia", tmp_path / "models")
    (mios / "vae" / "flux2-vae.safetensors").unlink()
    with pytest.raises(RuntimeError, match=r"^En esa carpeta no están: flux2-vae\.safetensors\."):
        instalar(cfg, mios)
    assert bajadas == [] and ordenes == []   # se dice antes de instalar nada


def test_requisitos_rocm_son_de_amd_y_para_python_312():
    ruedas = [l for l in inst.REQUISITOS_ROCM.read_text("utf-8").splitlines() if l and not l.startswith("#")]
    assert all(l.startswith("https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/") for l in ruedas)
    assert any("/torch-" in l and "cp312" in l for l in ruedas)


@pytest.mark.gpu
def test_dibujo_real(tmp_path):
    import cv2
    from motor.config import cargar
    from motor.klein import cerrar, dibujar, arrancar, vivo
    cfg = cargar()
    try:
        arrancar(cfg)
        dibujar(cfg, "a red apple, flat cartoon, plain beige background", [], tmp_path / "m.png", 512, 512, 11)
    finally:
        cerrar(cfg)
    assert cv2.imread(str(tmp_path / "m.png")).shape == (512, 512, 3)
    assert not vivo(cfg)


def test_instalacion_cortada_se_retoma(monkeypatch, tmp_path):
    import subprocess
    cfg = cfg_de_prueba(tmp_path)
    _modelos_de("completa", "nvidia", cfg.programa / "modelos" / "comfy")
    ordenes, fallar = [], [True]
    def uv_falso(*args, cwd=None):
        ordenes.append(args[0])
        if args[0] == "venv":
            py = python_de_venv(Path(args[-1])); py.parent.mkdir(parents=True); py.write_text("")
        if args[0] == "pip" and fallar[0]:
            fallar[0] = False
            raise subprocess.CalledProcessError(1, "uv pip install")   # se cayó la red bajando torch
    monkeypatch.setattr(comun, "bajar", _zip_falso); monkeypatch.setattr(comun, "uv", uv_falso)
    with pytest.raises(subprocess.CalledProcessError):
        instalar(cfg)
    ordenes.clear()
    instalar(cfg)
    assert ordenes == ["pip", "pip"]                                    # no dice «listo» con el entorno a medias
    ordenes.clear()
    instalar(cfg)
    assert ordenes == []


# --- no tocar lo ajeno, no dejar nada a medias -------------------------------------------------------------

@pytest.mark.parametrize("con_main", [False, True])
def test_un_comfyui_puesto_a_mano_no_se_toca(tmp_path, de_mentira, con_main):
    suya = tmp_path / "ComfyUI_windows_portable"
    (suya / "models").mkdir(parents=True)
    (suya / "models" / "mio.safetensors").write_bytes(b"y"); (suya / "extra_model_paths.yaml").write_text("mio: 1")
    if con_main:
        (suya / "main.py").write_text(""); (suya / "requirements.txt").write_text("")
    with pytest.raises(RuntimeError, match="puesto a mano"):
        instalar(cfg_de_prueba(tmp_path, comfy_dir=suya))
    assert (suya / "models" / "mio.safetensors").exists() and (suya / "extra_model_paths.yaml").read_text() == "mio: 1"
    assert de_mentira == ([], [])


def test_lo_descomprimido_pasa_a_su_sitio_de_una_vez(tmp_path, de_mentira, monkeypatch):
    """Todo se arma dentro de la carpeta del programa (mismo disco): un corte nunca deja ComfyUI a medio copiar."""
    cfg = cfg_de_prueba(tmp_path, dibujos_calidad="media")
    pasos = []
    de_verdad = disco.renombrar
    monkeypatch.setattr(disco, "renombrar", lambda de, a: (pasos.append((Path(de), Path(a))), de_verdad(de, a)))
    monkeypatch.setattr("shutil.move", lambda *a: pytest.fail("move copia archivo por archivo entre discos"))
    instalar(cfg)
    assert [a for _, a in pasos] == [cfg.comfy_dir, cfg.comfy_dir / "custom_nodes" / "ComfyUI-GGUF"]
    assert all(de.is_relative_to(cfg.programa) for de, _ in pasos)
    assert not any((cfg.programa / "temporal").iterdir())   # y no deja restos
