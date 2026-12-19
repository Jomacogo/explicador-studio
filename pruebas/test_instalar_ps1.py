"""instalar.ps1 de verdad, en una carpeta de prueba: el mismo comando que pega la gente (`irm … | iex`), con la política de
ejecución que trae Windows y el zip servido por HTTP. No baja los motores ni Claude ni abre el programa."""
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from conftest import RAIZ

pytestmark = [pytest.mark.lento, pytest.mark.skipif(sys.platform != "win32", reason="el instalador es para Windows")]
OCULTO = 0x08000000
CACHE = subprocess.run(["uv", "cache", "dir"], capture_output=True, text=True, creationflags=OCULTO).stdout.strip() if sys.platform == "win32" else ""
LIMPIAR = ("UV_PROJECT_ENVIRONMENT", "VIRTUAL_ENV", "PYTHONPATH", "PLAYWRIGHT_BROWSERS_PATH", "EXPLICADOR_PROGRAMA", "EXPLICADOR_DATOS")


@pytest.fixture(scope="module")
def sitio(tmp_path_factory):
    """Sirve instalar.ps1 y el zip como lo hace GitHub."""
    t = tmp_path_factory.mktemp("sitio")
    (t / "dist").mkdir()
    (t / "dist" / "index.html").write_text("<html>", "utf-8")
    r = subprocess.run([sys.executable, "herramientas/armar_version.py", "--salida", str(t / "v.zip"), "--dist", str(t / "dist"), "--sin-compilar"],
                       cwd=RAIZ, capture_output=True, creationflags=OCULTO)
    assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
    ps1 = (RAIZ / "instalar.ps1").read_bytes()
    assert ps1.count(b"$minimoGB = 30") == 1   # la gente sí necesita 30 GB; aquí no se bajan los modelos y la máquina de GitHub tiene 23
    archivos = {"/instalar.ps1": (ps1.replace(b"$minimoGB = 30", b"$minimoGB = 3"), "text/plain; charset=utf-8"),
                "/v.zip": ((t / "v.zip").read_bytes(), "application/octet-stream"), "/roto.zip": (b"no es un zip", "application/octet-stream")}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            cuerpo, tipo = archivos.get(self.path, (b"", None))
            self.send_response(200 if tipo else 404)
            self.send_header("Content-Type", tipo or "text/plain"); self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers(); self.wfile.write(cuerpo)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield SimpleNamespace(base=f"http://127.0.0.1:{srv.server_port}", carpeta=t)
    srv.shutdown()


def _correr(sitio, atajos, en=None, zip_="/v.zip", archivo=None, **mas):
    env = {k: v for k, v in os.environ.items() if k not in LIMPIAR}
    env.update(EXPLICADOR_ZIP=sitio.base + zip_, EXPLICADOR_ATAJOS_EN=str(atajos), EXPLICADOR_SIN_MONTAJE="1", EXPLICADOR_SIN_CLAUDE="1",
               EXPLICADOR_NO_ABRIR="1", UV_CACHE_DIR=CACHE, UV_PROJECT_ENVIRONMENT=str(sitio.carpeta / "otro-entorno"), **mas)   # una variable ajena no estorba
    if en:
        env["EXPLICADOR_INSTALAR_EN"] = str(en)
    orden = (["-ExecutionPolicy", "Bypass", "-File", str(archivo)] if archivo
             else ["-ExecutionPolicy", "Restricted", "-Command", f"irm {sitio.base}/instalar.ps1 | iex; Write-Output \"FIN $ErrorActionPreference\""])
    r = subprocess.run(["powershell", "-NoProfile", *orden], env=env, cwd=RAIZ, stdin=subprocess.DEVNULL, capture_output=True,
                       creationflags=OCULTO, timeout=900)
    r.texto, r.errores = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    return r


def _atajo(lnk) -> dict:
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}'); [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
          "@{destino=$s.TargetPath; con=$s.Arguments; en=$s.WorkingDirectory; icono=$s.IconLocation} | ConvertTo-Json")
    return json.loads(subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, creationflags=OCULTO).stdout)


@pytest.fixture(scope="module")
def puesto(sitio, tmp_path_factory):
    t = tmp_path_factory.mktemp("pc")
    destino, atajos = t / "Jósé Peña con espacios" / "ExplicadorStudio", t / "atajos"
    r = _correr(sitio, atajos, destino)
    assert r.returncode == 0, r.texto[-3000:] + r.errores[-3000:]
    return SimpleNamespace(raiz=destino, programa=destino / "programa", atajos=atajos, r=r, t=t)


def test_instalar_en_una_carpeta_con_tildes(puesto, sitio):
    p = puesto.programa
    assert (p / ".instalado").exists() and (p / ".venv" / "Scripts" / "pythonw.exe").exists() and (p / "interfaz" / "dist" / "index.html").exists()
    assert not (p / "pruebas").exists() and not (sitio.carpeta / "otro-entorno").exists()
    assert sorted(x.name for x in puesto.raiz.iterdir()) == ["atajos.json", "programa"]   # no deja restos
    lnk = sorted(puesto.atajos.rglob("*.lnk"))
    assert len(lnk) == 2 and {x.name for x in lnk} == {"Explicador Studio.lnk"}
    assert sorted(json.loads((puesto.raiz / "atajos.json").read_text("utf-8"))["atajos"]) == [str(x) for x in lnk]
    for x in lnk:
        a = _atajo(x)
        assert a["destino"] == str(p / ".venv" / "Scripts" / "pythonw.exe") and a["con"] == "-m app" and a["en"] == str(p)   # sin consola
        assert a["icono"].startswith(str(p / "app" / "icono.ico"))
    assert "Error" not in puesto.r.errores and "CategoryInfo" not in puesto.r.errores + puesto.r.texto
    assert "Listo: Explicador Studio quedó instalado en" in puesto.r.texto and str(puesto.raiz) in puesto.r.texto
    assert "FIN Continue" in puesto.r.texto   # no cambia la sesión de PowerShell de la persona


def test_lo_instalado_funciona_y_sabe_donde_vive(puesto):
    env = {k: v for k, v in os.environ.items() if k not in LIMPIAR}
    r = subprocess.run([str(puesto.programa / ".venv" / "Scripts" / "python.exe"), "-X", "utf8", "-c",
                        "import app.servidor, sys; from motor import config; from app import VERSION, desinstalar; c = config.cargar();"
                        "print(c.programa); print(VERSION); print(desinstalar._dentro(sys._base_executable, c.programa))"],
                       cwd=puesto.programa, env=env, capture_output=True, text=True, encoding="utf-8", creationflags=OCULTO)
    assert r.stdout.splitlines() == [str(puesto.raiz), "0.1.1", "False"], r.stderr   # Python queda fuera: se puede desinstalar


def test_el_mismo_comando_actualiza(puesto, sitio):
    """Sin decirle dónde: lo sabe por el atajo. Conserva el entorno, los modelos y los videos; quita lo que ya no va."""
    modelos, videos, viejo = puesto.raiz / "modelos" / "m.gguf", puesto.t / "Videos" / "v.mp4", puesto.programa / "motor" / "viejo.py"
    marca = puesto.programa / ".venv" / "marca.txt"
    for f in (modelos, videos, viejo, marca):
        f.parent.mkdir(parents=True, exist_ok=True); f.write_text("x", "utf-8")
    r = _correr(sitio, puesto.atajos, archivo=RAIZ / "instalar.ps1")   # descargado y corrido como archivo
    assert r.returncode == 0, r.texto[-3000:] + r.errores[-3000:]
    assert "quedó actualizado en" in r.texto   # y con sus tildes, aunque PowerShell 5.1 lo lea como ANSI
    assert modelos.exists() and videos.exists() and marca.exists() and not viejo.exists()
    assert sorted(x.name for x in puesto.raiz.iterdir()) == ["atajos.json", "modelos", "programa"]


def test_con_el_programa_abierto_no_toca_nada(puesto, sitio):
    p = subprocess.Popen([str(puesto.programa / ".venv" / "Scripts" / "pythonw.exe"), "-c", "import time; time.sleep(120)"],
                         cwd=puesto.programa, creationflags=OCULTO)
    try:
        time.sleep(1)
        r = _correr(sitio, puesto.atajos, archivo=RAIZ / "instalar.ps1")
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True, creationflags=OCULTO)
    assert r.returncode == 1 and "Explicador Studio está abierto. Ciérralo con «Salir» y vuelve a correr el comando." in r.texto
    assert (puesto.programa / ".instalado").exists() and not (puesto.raiz / "programa.nueva").exists()


def test_un_zip_roto_deja_la_version_de_antes(puesto, sitio):
    for malo in ("/roto.zip", "/no-esta.zip"):
        r = _correr(sitio, puesto.atajos, zip_=malo, archivo=RAIZ / "instalar.ps1")
        assert r.returncode == 1 and "No se pudo bajar Explicador Studio" in r.texto, r.texto
        assert "CategoryInfo" not in r.texto + r.errores   # un mensaje, no un rastro de PowerShell
        assert (puesto.programa / "app" / "lanzador.py").exists() and not (puesto.raiz / "programa.nueva").exists()


def test_sin_espacio_dice_cuanto_hay(sitio, tmp_path):
    f = tmp_path / "instalar.ps1"
    u = (RAIZ / "instalar.ps1").read_text("utf-8")
    assert u.count("$minimoGB = 30") == 1
    f.write_text(u.replace("$minimoGB = 30", "$minimoGB = 999999"), "utf-8", newline="\n")
    r = _correr(sitio, tmp_path / "atajos", tmp_path / "ExplicadorStudio", archivo=f)
    assert r.returncode == 1 and "Hacen falta 999999 GB libres" in r.texto and "GB libres en" in r.texto
    assert "EXPLICADOR_INSTALAR_EN" in r.texto and not (tmp_path / "ExplicadorStudio").exists()


def test_una_carpeta_con_otras_cosas_no_se_mezcla(sitio, tmp_path):
    """Desinstalar borra la carpeta entera: si ya tenía cosas de la persona, el programa va en una propia adentro."""
    (tmp_path / "Mis cosas").mkdir(); (tmp_path / "Mis cosas" / "tesis.docx").write_text("x")
    r = _correr(sitio, tmp_path / "atajos", tmp_path / "Mis cosas", zip_="/roto.zip", archivo=RAIZ / "instalar.ps1")
    assert str(tmp_path / "Mis cosas" / "ExplicadorStudio") in r.texto and [x.name for x in (tmp_path / "Mis cosas").iterdir()] == ["tesis.docx"]


def test_una_carpeta_ajena_con_el_mismo_nombre_tampoco(sitio, tmp_path):
    suya = tmp_path / "ExplicadorStudio"
    suya.mkdir(); (suya / "mis videos viejos.txt").write_text("x")
    r = _correr(sitio, tmp_path / "atajos", suya, zip_="/roto.zip", archivo=RAIZ / "instalar.ps1")
    assert str(suya / "ExplicadorStudio") in r.texto and [x.name for x in suya.iterdir()] == ["mis videos viejos.txt"]


def test_si_no_se_pueden_bajar_las_piezas_sigue_la_version_de_antes(puesto, sitio, tmp_path):
    """Actualizar sin red no deja a nadie sin programa."""
    viejo, marca = puesto.programa / "app" / "de_antes.py", puesto.programa / ".venv" / "marca2.txt"
    for f in (viejo, marca):
        f.write_text("x", "utf-8")
    u = (RAIZ / "instalar.ps1").read_text("utf-8")
    assert u.count("@('sync', ") == 1
    f = tmp_path / "instalar.ps1"
    f.write_text(u.replace("@('sync', ", "@('sync', '--no-existe', "), "utf-8", newline="\n")
    r = _correr(sitio, puesto.atajos, archivo=f)
    assert r.returncode == 1 and "No se pudieron instalar las piezas del programa" in r.texto and "Sigue la versión de antes" in r.texto, r.texto
    assert viejo.exists() and marca.exists() and (puesto.programa / ".instalado").exists()
    assert not (puesto.raiz / "programa.nueva").exists() and not (puesto.raiz / "programa.anterior").exists()
