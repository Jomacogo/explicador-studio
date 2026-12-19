"""Estado de los componentes, instalación desde la cola y mensajes de lo que falta."""
import json
import sys
import time
from pathlib import Path

import pytest

from app import componentes
from app.equipo import Equipo, Tarjeta
from app.trabajos import Cola, Ocupado
from conftest import FALSOS, MOTOR_FALSO, cfg_de_prueba, cliente_de_prueba, config_claude_falso, esperar, proyecto_mini
from motor import config
from motores import montaje, perfiles
from motores.imagen import instalar as imagen

INSTALADOR_FALSO = [sys.executable, "-u", str(FALSOS / "instalador_falso.py")]
EQUIPO_4060 = Equipo("Windows 11", True, 32768, 200_000,
                     [Tarjeta("nvidia", "NVIDIA GeForce RTX 4060 Ti", 8188, "617.14", 8.9, False)])
EQUIPO_AMD = Equipo("Windows 11", True, 32768, 200_000, [Tarjeta("amd", "AMD Radeon RX 7900 XTX", 24560, "32.0", None, False)])
EQUIPO_6GB = Equipo("Windows 11", True, 16384, 200_000, [Tarjeta("nvidia", "NVIDIA GeForce RTX 3050", 6144, "560", 8.6, False)])
EQUIPO_VIEJO = Equipo("Windows 10", False, 16384, 200_000, [Tarjeta("nvidia", "NVIDIA GeForce GTX 1060", 6144, "560", 6.1, False)])


@pytest.fixture(autouse=True)
def equipo_fijo(monkeypatch):
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_4060)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    """Un PC recién estrenado: sin ffmpeg ni Chromium, aunque el de la prueba los tenga."""
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(tmp_path / "sin navegadores"))
    return cfg_de_prueba(tmp_path, ffmpeg="no-hay-ffmpeg", ffprobe="no-hay-ffprobe")


@pytest.fixture
def cola(cfg):
    c = Cola(cfg, motor=MOTOR_FALSO, instalador=INSTALADOR_FALSO)
    yield c
    c.apagar()


def _conf(tmp_path, monkeypatch, **d):
    (tmp_path / "inst.json").write_text(json.dumps(d), "utf-8")
    monkeypatch.setenv("INSTALADOR_FALSO", str(tmp_path / "inst.json"))


def _pedidos(cfg):
    f = cfg.programa / "instalador_falso.jsonl"
    return [json.loads(l) for l in f.read_text("utf-8").splitlines()] if f.exists() else []


def poner_dibujos(cfg):
    """Deja el motor de dibujo como recién instalado (archivos vacíos)."""
    (cfg.comfy_dir).mkdir(parents=True, exist_ok=True)
    (cfg.comfy_dir / "main.py").write_text(""); (cfg.comfy_dir / "requirements.txt").write_text("aiohttp\n")
    Path(cfg.comfy_python).parent.mkdir(parents=True, exist_ok=True); Path(cfg.comfy_python).write_text("")
    (Path(cfg.comfy_python).parent.parent / "explicador-listo.txt").write_text(imagen.huella(cfg))
    for a in perfiles.archivos_dibujo(cfg.dibujos_calidad, cfg.tarjeta):
        f = imagen.carpeta_propia(cfg) / a["carpeta"] / a["nombre"]
        f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(b"x")


# --- la cola ---------------------------------------------------------------------------------------------------

def test_instalar_es_un_trabajo_sin_video(cfg, cola):
    t = esperar(cola.agregar(None, "instalar", {"que": "voz"}))
    assert t.estado == "hecho", t.mensaje
    assert t.proyecto == "" and t.registro.parent == cfg.datos / "registro" and t.registro.name.endswith("_instalar_voz.log")
    assert t.progreso["fase"] == "descarga" and t.progreso["total"] == 100 and t.dict()["que"] == "voz"
    assert "Motor de voz listo." in t.registro.read_text("utf-8")


def test_instalar_pasa_la_tarjeta_y_las_carpetas(cfg, cola):
    esperar(cola.agregar(None, "instalar", {"que": "dibujos", "tarjeta": "amd", "vram": 24560, "modelos": "D:/mis modelos"}))
    assert _pedidos(cfg) == [["dibujos", "--modelos", "D:/mis modelos", "--tarjeta", "amd", "--vram", "24560"]]


def test_instalar_va_de_a_uno_con_los_videos(cfg, cola, monkeypatch, tmp_path):
    _conf(tmp_path, monkeypatch, espera=0.5)
    a = cola.agregar(None, "instalar", {"que": "voz"})
    b = cola.agregar(proyecto_mini(cfg), "voz")
    limite = time.time() + 10
    while a.estado != "corriendo":
        assert time.time() < limite
        time.sleep(0.02)
    assert b.estado == "en_cola" and cola.posicion(b) == 1
    assert b.dict()["restante_s"] and a.dict()["restante_s"] is None or a.dict()["restante_s"] >= 0
    esperar(b)


def test_no_se_instala_dos_veces_lo_mismo_a_la_vez(cfg, cola, monkeypatch, tmp_path):
    _conf(tmp_path, monkeypatch, espera=0.5)
    cola.agregar(None, "instalar", {"que": "voz"})
    cola.agregar(None, "instalar", {"que": "montaje"})   # otra cosa sí: queda en la cola
    with pytest.raises(Ocupado, match="^Eso ya se está instalando.$"):
        cola.agregar(None, "instalar", {"que": "voz"})


def test_al_terminar_recarga_la_config(cfg, cola, monkeypatch, tmp_path):
    _conf(tmp_path, monkeypatch, guarda={"voz_modelo": "pequena", "tarjeta": "amd"})
    programa = cfg.programa
    esperar(cola.agregar(None, "instalar", {"que": "voz"}))
    assert (cola.cfg.voz_modelo, cola.cfg.tarjeta) == ("pequena", "amd")
    assert cola.cfg.programa == programa and cola.cfg.voz_python == programa / "motores" / "voz" / ".venv" / "Scripts" / "python.exe" \
        or sys.platform != "win32"


def test_instalacion_que_falla_dice_por_que(cfg, cola, monkeypatch, tmp_path):
    _conf(tmp_path, monkeypatch, falla={"voz": "Se cortó la conexión."})
    t = esperar(cola.agregar(None, "instalar", {"que": "voz"}))
    assert t.estado == "error" and t.mensaje == "Se cortó la conexión."
    m = componentes.estado(cfg, cola)["motores"]["voz"]
    assert m["estado"] == "error" and m["mensaje"] == "Se cortó la conexión."


def test_cancelar_una_instalacion(cfg, cola, monkeypatch, tmp_path):
    _conf(tmp_path, monkeypatch, espera=5)
    t = cola.agregar(None, "instalar", {"que": "voz"})
    while t.progreso is None:
        time.sleep(0.02)
    assert componentes.estado(cfg, cola)["motores"]["voz"]["estado"] == "instalando"
    assert cola.cancelar(t.id) and t.estado == "cancelado"
    assert componentes.estado(cfg, cola)["motores"]["voz"]["estado"] == "falta"


def test_lo_que_no_se_sabe_instalar(cola):
    with pytest.raises(ValueError):
        cola.agregar(None, "instalar", {"que": "otra cosa"})


# --- lo que falta para hacer un video ----------------------------------------------------------------------------

def test_video_sin_el_nivel_instalado_no_arranca(cfg):
    cola = Cola(cfg)   # con el motor de verdad
    try:
        pid = proyecto_mini(cfg)
        with pytest.raises(ValueError, match=r"^Falta instalar el motor de dibujo\. Ve a Componentes\.$"):
            cola.agregar(pid, "dibujos")
        with pytest.raises(ValueError, match=r"^Falta instalar el motor de voz\. Ve a Componentes\.$"):
            cola.agregar(pid, "voz")
        with pytest.raises(ValueError, match=r"^Falta instalar las herramientas del montaje\. Ve a Componentes\.$"):
            cola.agregar(pid, "listo")
        assert cola.lista() == []
    finally:
        cola.apagar()


def test_todo_trabajo_de_un_video_dice_que_necesita():
    """Sin esto un trabajo empieza con los motores sin instalar y falla a la mitad."""
    from app.trabajos import TIPOS
    assert set(componentes.NECESITA) == set(TIPOS) - {"instalar"}
    assert componentes.NECESITA["sacar_shorts"] == componentes.NECESITA["auto"]


def test_cambiar_de_nivel_sin_bajarlo_cuenta_como_que_falta(cfg):
    poner_dibujos(cfg)
    assert componentes.que_falta(cfg, "dibujos") is None
    cfg.dibujos_calidad = "media"
    assert componentes.que_falta(cfg, "dibujos") == "Falta instalar el motor de dibujo. Ve a Componentes."
    assert "flux-2-klein-4b-Q5_K_M.gguf" in componentes.faltas(cfg)["dibujos"]


def test_una_instalacion_a_medias_no_esta_lista(cfg):
    poner_dibujos(cfg)
    (Path(cfg.comfy_python).parent.parent / "explicador-listo.txt").unlink()   # el entorno no terminó de instalarse
    assert componentes.que_falta(cfg, "dibujos")


def test_chromium_de_otra_version_no_vale(tmp_path, monkeypatch):
    nav = tmp_path / "navegador"
    (nav / "chromium_headless_shell-1").mkdir(parents=True); (nav / "chromium_headless_shell-1" / "INSTALLATION_COMPLETE").write_text("")
    assert not montaje.hay_chromium(nav)   # quedó el de antes de actualizar el programa
    d = montaje.carpeta_chromium(nav); d.mkdir(); (d / "INSTALLATION_COMPLETE").write_text("")
    assert montaje.hay_chromium(nav)


# --- la API ------------------------------------------------------------------------------------------------------

def test_componentes_dice_que_falta_y_que_se_recomienda(tmp_path, cfg, cola):
    r = cliente_de_prueba(tmp_path, cola).get("/api/componentes").json()
    assert r["recomendacion"]["dibujos"] == "completa" and r["motores"]["dibujos"]["estado"] == "falta"
    assert r["equipo"]["tarjetas"][0]["nombre"] == "NVIDIA GeForce RTX 4060 Ti"
    assert r["elegido"] == {"dibujos": "completa", "voz": "grande"} and r["instalando"] is None
    n = r["niveles"]
    assert n["completa"]["bytes"] > n["media"]["bytes"] > n["liviana"]["bytes"] and n["media"]["tarda_s"] > n["completa"]["tarda_s"]
    assert r["motores"]["claude"]["listo"] is True


def test_lo_instalado_sale_listo(tmp_path, cfg, cola):
    poner_dibujos(cfg)
    m = cliente_de_prueba(tmp_path, cola).get("/api/componentes").json()["motores"]["dibujos"]
    assert m == {"estado": "listo", "falta": [], "mensaje": None}


def test_el_equipo_se_detecta_una_vez(tmp_path, cola, monkeypatch):
    veces = []
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: veces.append(1) or EQUIPO_4060)
    c = cliente_de_prueba(tmp_path, cola)
    c.get("/api/componentes"); c.get("/api/componentes")
    assert veces == [1]


def test_instalar_con_carpeta_sin_modelos_lo_dice(tmp_path, cola):
    (tmp_path / "vacia").mkdir()
    c = cliente_de_prueba(tmp_path, cola)
    r = c.post("/api/componentes/instalar", json={"que": "dibujos", "modelos": str(tmp_path / "vacia")})
    assert r.status_code == 422 and r.json()["mensaje"].startswith("En esa carpeta no están: flux-2-klein-4b-fp8.safetensors")
    r = c.post("/api/componentes/instalar", json={"que": "voz", "hf": str(tmp_path / "vacia")})
    assert r.status_code == 422 and r.json()["mensaje"].startswith("En esa carpeta no están: Qwen3-TTS")
    assert cola.lista() == []


def test_vale_la_carpeta_de_comfyui_o_la_de_models(tmp_path, cfg, cola):
    models = tmp_path / "ComfyUI_portable" / "ComfyUI" / "models"
    for a in perfiles.archivos_dibujo("completa", "nvidia"):
        (models / a["carpeta"]).mkdir(parents=True, exist_ok=True); (models / a["carpeta"] / a["nombre"]).write_bytes(b"x")
    c = cliente_de_prueba(tmp_path, cola)
    r = c.post("/api/componentes/instalar", json={"que": "dibujos", "modelos": str(tmp_path / "ComfyUI_portable")})
    assert r.status_code == 202, r.text
    esperar(cola._todos[-1])
    assert _pedidos(cfg)[0][1:3] == ["--modelos", str(models)]


def test_instalar_todo_pone_solo_lo_que_falta(tmp_path, cfg, cola):
    poner_dibujos(cfg)
    r = cliente_de_prueba(tmp_path, cola).post("/api/componentes/instalar", json={"que": "todo"})
    assert r.status_code == 202 and [t["que"] for t in r.json()] == ["montaje", "voz"]   # Claude y dibujos ya están
    esperar(cola._todos[-1])
    assert _pedidos(cfg)[1] == ["voz", "--tarjeta", "nvidia", "--vram", "8188"]


def test_instalar_dos_veces_devuelve_la_que_ya_va(tmp_path, cola, monkeypatch):
    _conf(tmp_path, monkeypatch, espera=0.5)
    c = cliente_de_prueba(tmp_path, cola)
    uno = c.post("/api/componentes/instalar", json={"que": "voz"}).json()
    dos = c.post("/api/componentes/instalar", json={"que": "voz"})
    assert dos.status_code == 202 and dos.json()[0]["id"] == uno[0]["id"] and len(cola.lista()) == 1


def test_equipo_que_no_puede_no_baja_gigas_en_vano(tmp_path, cola, monkeypatch):
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_VIEJO)
    c = cliente_de_prueba(tmp_path, cola)
    for que in ("dibujos", "voz", "todo"):
        r = c.post("/api/componentes/instalar", json={"que": que})
        assert r.status_code == 422 and r.json()["mensaje"].startswith("Todavía no se puede en este equipo.")
    assert c.post("/api/componentes/instalar", json={"que": "montaje"}).status_code == 202


def test_amd_recien_detectada_instala_para_amd(tmp_path, cfg, cola, monkeypatch):
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_AMD)
    c = cliente_de_prueba(tmp_path, cola)
    assert "flux-2-klein-4b-Q8_0.gguf" in c.get("/api/componentes").json()["motores"]["dibujos"]["falta"]
    c.post("/api/componentes/instalar", json={"que": "voz"}); esperar(cola._todos[-1])
    assert _pedidos(cfg) == [["voz", "--tarjeta", "amd", "--vram", "24560"]]


def test_la_primera_vez_se_instala_el_nivel_recomendado(tmp_path, cfg, cola, monkeypatch):
    """Con 6 GB, «Instalar lo que falta» no puede bajar Completa: no cabría en la tarjeta."""
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_6GB)
    c = cliente_de_prueba(tmp_path, cola)
    r = c.get("/api/componentes").json()
    assert r["elegido"] == {"dibujos": "media", "voz": "pequena"}
    assert "flux-2-klein-4b-Q5_K_M.gguf" in r["motores"]["dibujos"]["falta"]
    assert cfg.dibujos_calidad == "completa"   # mirar no cambia nada
    c.post("/api/componentes/instalar", json={"que": "dibujos"})
    assert (cfg.dibujos_calidad, cfg.voz_modelo) == ("media", "pequena")
    assert config.cargar(cfg.datos).dibujos_calidad == "media"   # lo lee el instalador, que es otro proceso


def test_con_algo_instalado_no_cambia_el_nivel_solo(tmp_path, cfg, cola, monkeypatch):
    poner_dibujos(cfg)
    monkeypatch.setattr(componentes.equipo, "detectar", lambda p: EQUIPO_6GB)
    c = cliente_de_prueba(tmp_path, cola)
    assert c.get("/api/componentes").json()["elegido"] == {"dibujos": "completa", "voz": "grande"}
    c.post("/api/componentes/instalar", json={"que": "voz"})
    assert (cfg.dibujos_calidad, cfg.voz_modelo) == ("completa", "grande")


def test_que_raro_se_rechaza(tmp_path, cola):
    assert cliente_de_prueba(tmp_path, cola).post("/api/componentes/instalar", json={"que": "virus"}).status_code == 422


def test_buscar_carpeta(tmp_path, cola, monkeypatch):
    c = cliente_de_prueba(tmp_path, cola)
    monkeypatch.setattr(componentes, "elegir_carpeta", lambda: "D:/Jósé Peña/models")
    assert c.post("/api/componentes/buscar-carpeta").json() == {"carpeta": "D:/Jósé Peña/models"}
    monkeypatch.setattr(componentes, "elegir_carpeta", lambda: None)
    assert c.post("/api/componentes/buscar-carpeta").json() == {"carpeta": None}


def test_el_dialogo_corre_aparte_y_sin_consola(monkeypatch):
    from types import SimpleNamespace
    vistos = []
    monkeypatch.setattr(componentes.subprocess, "run", lambda o, **k: vistos.append((o, k)) or SimpleNamespace(
        returncode=0, stdout="D:/Jósé Peña/models\n".encode("utf-8")))
    assert componentes.elegir_carpeta() == "D:/Jósé Peña/models"
    if sys.platform == "win32":
        assert vistos[0][1]["creationflags"] & 0x08000000


def test_salir_avisa_si_instala(tmp_path, cola, monkeypatch):
    _conf(tmp_path, monkeypatch, espera=1)
    c = cliente_de_prueba(tmp_path, cola)
    c.post("/api/componentes/instalar", json={"que": "voz"})
    r = c.post("/api/salir")
    assert r.status_code == 409 and "sigue donde quedó" in r.json()["mensaje"]


def test_sin_claude_se_puede_instalar_desde_la_aplicacion(tmp_path, cfg, cola, monkeypatch):
    from app import claude
    monkeypatch.setattr(claude, "exe_claude", lambda: None)
    c = cliente_de_prueba(tmp_path, cola)
    m = c.get("/api/componentes").json()["motores"]["claude"]
    assert m["instalado"] is False and m["estado"] == "falta"
    r = c.post("/api/componentes/instalar", json={"que": "claude"})
    assert r.status_code == 202 and esperar(cola._todos[-1]).estado == "hecho"
    assert _pedidos(cfg)[0][0] == "claude"


def test_claude_recien_instalado_se_vuelve_a_mirar(cfg, cola, monkeypatch):
    """Sin esto, la pantalla seguiría diciendo que falta durante el minuto que dura la memoria de claude.estado."""
    from app import claude
    claude._CACHE[("x",)] = (time.time(), {"listo": False})
    esperar(cola.agregar(None, "instalar", {"que": "claude"}))
    assert ("x",) not in claude._CACHE


def test_recargar_no_cambia_la_carpeta_del_programa(cfg):
    programa = cfg.programa
    config.recargar(cfg)   # las variables de esta prueba ya no están puestas
    assert cfg.programa == programa and cfg.comfy_dir == programa / "motores" / "imagen" / "ComfyUI"


def test_claude_viejo_se_distingue_de_sin_sesion(tmp_path, monkeypatch):
    c = cliente_de_prueba(tmp_path)
    for mensaje, viejo in ((componentes.claude.VIEJO, True), (componentes.claude.SIN_SESION, False)):
        monkeypatch.setattr(componentes.claude, "estado", lambda exe, m=mensaje: {
            "listo": False, "instalado": True, "sesion": False, "version": "1.0.0", "mensaje": m})
        assert c.get("/api/componentes").json()["motores"]["claude"]["viejo"] is viejo


def test_el_estado_dice_si_hay_fotos_y_el_repositorio_se_abre_afuera(tmp_path, monkeypatch):
    from app import sistema
    from app.ajustes import REPOSITORIO
    abiertos = []
    monkeypatch.setattr(sistema, "_lanzar", abiertos.append)
    c = cliente_de_prueba(tmp_path)
    assert c.get("/api/estado").json()["fotos"] is True
    c.app.state.cfg.fotos_archivo = False
    assert c.get("/api/estado").json()["fotos"] is False
    assert c.post("/api/abrir", json={"que": "repositorio"}).json() == {"ok": True} and abiertos == [REPOSITORIO]
