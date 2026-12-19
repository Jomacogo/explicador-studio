"""Ayudas compartidas por las pruebas."""
import re
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from motor.config import Config, cargar

RAIZ = Path(__file__).resolve().parent.parent


def patrones_locales() -> list[str]:
    """Lo que no debe salir publicado (usuario, correo, canales): solo lo tiene quien publica, nunca va en el repositorio."""
    f = RAIZ / "herramientas" / "patrones_locales.txt"
    return [l.strip().lower() for l in f.read_text("utf-8").splitlines() if l.strip()] if f.exists() else []

DATOS = Path(__file__).resolve().parent / "datos"
FALSOS = Path(__file__).resolve().parent / "falsos"
MOTOR_FALSO = [sys.executable, "-u", str(FALSOS / "motor_falso.py")]
CLAUDE_FALSO = [sys.executable, "-u", str(FALSOS / "claude_falso.py")]


_abrir = subprocess.Popen.__init__


def _sin_ventanas(self, *a, **k):
    """Freno: una prueba nunca abre una consola a la vista de la persona (falla antes de abrirla)."""
    orden = a[0] if a else k.get("args", "")
    texto = orden if isinstance(orden, str) else " ".join(map(str, orden)) if isinstance(orden, (list, tuple)) else str(orden)
    visible = re.search(r"\bcmd(\.exe)?\s+/[ck]\b.*\bstart\b", texto, re.I) or (k.get("creationflags") or 0) & 0x18
    assert not visible, f"esto abriría una ventana de consola: {texto[:200]}"
    _abrir(self, *a, **k)


subprocess.Popen.__init__ = _sin_ventanas


@pytest.fixture(autouse=True)
def _claude_de_mentira(monkeypatch, tmp_path):
    """Ninguna prueba llama al Claude Code de verdad: todas usan el falso, con su registro en tmp_path."""
    import json
    monkeypatch.setenv("EXPLICADOR_CLAUDE", json.dumps(CLAUDE_FALSO))
    monkeypatch.setenv("CLAUDE_FALSO_LOG", str(tmp_path / "claude_falso.jsonl"))
    monkeypatch.delenv("CLAUDE_FALSO", raising=False)
    try:
        from app import claude
        claude._CACHE.clear()
    except ImportError:
        pass
    yield


def config_claude_falso(tmp_path: Path, monkeypatch, **cfg) -> Path:
    """Escribe la config del Claude falso (ver pruebas/falsos/claude_falso.py) y la activa."""
    import json
    f = tmp_path / "claude_falso.json"
    f.write_text(json.dumps(cfg), "utf-8")
    monkeypatch.setenv("CLAUDE_FALSO", str(f))
    return f


def llamadas_claude(tmp_path: Path) -> list[dict]:
    """Lo que anotó el Claude falso: una línea {args, cwd, encargo} por llamada."""
    import json
    f = tmp_path / "claude_falso.jsonl"
    return [json.loads(l) for l in f.read_text("utf-8").splitlines() if l.strip()] if f.exists() else []


def cfg_de_prueba(tmp_path: Path, **cambios) -> Config:
    """Config aislada en tmp_path (datos/ y programa/), con `cambios` encima."""
    mp = pytest.MonkeyPatch()
    mp.setenv("EXPLICADOR_DATOS", str(tmp_path / "datos"))
    mp.setenv("EXPLICADOR_PROGRAMA", str(tmp_path / "programa"))
    try:
        c = cargar()
    finally:
        mp.undo()
    return replace(c, **cambios)


def cliente_de_prueba(tmp_path: Path, cola=None, puerto: int = 8765, dist: Path | None = None):
    """TestClient del servidor con la cookie de sesión ya puesta (pasa por /?t=)."""
    from fastapi.testclient import TestClient
    from app.servidor import DIST, crear_app
    cfg = cola.cfg if cola is not None else cfg_de_prueba(tmp_path)
    app = crear_app(cfg, "ficha-de-prueba", puerto, cola=cola, dist=dist if dist is not None else DIST)
    c = TestClient(app, base_url=f"http://127.0.0.1:{puerto}")
    assert c.get("/?t=ficha-de-prueba", follow_redirects=False).status_code == 303
    return c


def proyecto_mini(cfg: Config, tema: str = "Una casa en el mapa") -> str:
    """Proyecto nuevo de estilo fronteras con el guion mini de pruebas/datos."""
    import shutil
    from app.proyectos import carpeta, nuevo
    pid = nuevo(cfg, tema, "fronteras")
    shutil.copy(DATOS / "guion_mini" / "guion.yaml", carpeta(cfg, pid) / "guion.yaml")
    return pid


def esperar(t, seg: float = 20):
    """Espera a que el trabajo salga de en_cola/corriendo y lo devuelve."""
    limite = time.time() + seg
    while t.estado in ("en_cola", "corriendo"):
        assert time.time() < limite, f"el trabajo {t.tipo} sigue {t.estado} tras {seg} s"
        time.sleep(0.05)
    return t


@pytest.fixture
def cfg_y_cola(tmp_path):
    from app.trabajos import Cola
    cfg = cfg_de_prueba(tmp_path)
    cola = Cola(cfg, motor=MOTOR_FALSO)
    yield cfg, cola
    cola.apagar()


def servidor_en_hilo(app, puerto: int):
    """uvicorn de verdad en un hilo (como lo arranca el lanzador); espera a que acepte conexiones."""
    import threading
    import uvicorn
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_config=None, timeout_graceful_shutdown=3))
    hilo = threading.Thread(target=srv.run, daemon=True)
    hilo.start()
    limite = time.time() + 10
    while not srv.started:
        assert time.time() < limite and hilo.is_alive(), "el servidor no arrancó"
        time.sleep(0.05)
    return srv, hilo


def puerto_libre() -> int:
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ComfyFalso:
    """Servidor HTTP que imita lo que el motor usa de ComfyUI."""

    def __init__(self, cfg):
        import struct, zlib
        self.cfg, self.falla, self.prompts, self.subidas = cfg, False, [], []
        fila = b"\x00" + b"\xff\x00\x00" * 2
        crudo = zlib.compress(fila * 2)
        def trozo(t, d):
            return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
        self.png = (b"\x89PNG\r\n\x1a\n" + trozo(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 2, 0, 0, 0))
                    + trozo(b"IDAT", crudo) + trozo(b"IEND", b""))


@pytest.fixture
def comfy_falso(tmp_path):
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    puerto = puerto_libre()
    falso = ComfyFalso(cfg_de_prueba(tmp_path, comfy_url=f"http://127.0.0.1:{puerto}"))

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _responder(self, cuerpo, tipo="application/json"):
            b = cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
            self.send_response(200); self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

        def do_GET(self):
            if self.path.startswith("/history/"):
                if falso.falla:
                    self._responder({"p1": {"status": {"status_str": "error", "messages": ["sin memoria"]}, "outputs": {}}})
                else:
                    self._responder({"p1": {"status": {"status_str": "success"},
                                            "outputs": {"9": {"images": [{"filename": "a.png", "subfolder": "", "type": "output"}]}}}})
            elif self.path.startswith("/view"):
                self._responder(falso.png, "image/png")
            else:
                self._responder({})

        def do_POST(self):
            cuerpo = self.rfile.read(int(self.headers.get("Content-Length", 0)))
            if self.path == "/prompt":
                falso.prompts.append(json.loads(cuerpo)["prompt"]); self._responder({"prompt_id": "p1"})
            elif self.path == "/upload/image":
                falso.subidas.append(cuerpo); self._responder({"name": "x"})
            else:
                self._responder({})

    srv = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield falso
    srv.shutdown()


def tono_wav(ruta: Path, seg: float, sr: int = 24000) -> Path:
    import numpy as np
    import soundfile
    ruta.parent.mkdir(parents=True, exist_ok=True)
    soundfile.write(str(ruta), 0.3 * np.sin(2 * np.pi * 220 * np.arange(int(seg * sr)) / sr), sr, subtype="PCM_16")
    return ruta


def sintetizar_falso(items, voz, carpeta, cfg, idioma="es"):
    """Como motor.voz.sintetizar, sin GPU: un tono por palabra y 1,2 s de silencio tras cada punto."""
    import json
    import re
    import numpy as np
    import soundfile
    sr, salida = 24000, []
    for it in items:
        t, pal, partes = 0.1, [], [np.zeros(int(0.1 * sr))]
        for w in it["texto"].split():
            pal.append({"w": w, "s": round(t, 3), "e": round(t + 0.3, 3)})
            partes.append(0.3 * np.sin(2 * np.pi * 220 * np.arange(int(0.3 * sr)) / sr))
            hueco = 1.2 if re.search(r"[.?!]$", w) else 0.05
            partes.append(np.zeros(int(hueco * sr)))
            t += 0.3 + hueco
        soundfile.write(it["wav"], np.concatenate(partes), sr, subtype="PCM_16")
        c = {"texto": it["texto"], "voz": voz.nombre, "ref": voz.huella, "pal": pal, "nota": 1.0, "intentos": 1, "ok": True}
        Path(it["wav"] + ".json").write_text(json.dumps(c, ensure_ascii=False), "utf-8")
        salida.append(c)
    return salida
