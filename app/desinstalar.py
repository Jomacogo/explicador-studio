"""Desinstalar: borra la carpeta del programa (motores, modelos, navegador) y sus atajos. Los videos no se tocan.

Un programa abierto no puede borrar su propia carpeta en Windows: este archivo se copia a la carpeta temporal, se lanza
con el Python de base (el que está fuera de la carpeta) y espera a que el programa se cierre. Por eso, para borrar
solo usa la biblioteca estándar.

    python desinstalar.py --raiz CARPETA --atajos A.lnk B.lnk --esperar PID
"""
import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SIN_VENTANA = 0x08000000  # CREATE_NO_WINDOW
MARCA = Path("programa") / ".instalado"   # la deja el instalador: sin ella, esa carpeta no es de este programa
OCUPADO = "Hay un trabajo en marcha: espera a que termine para desinstalar."


def _esperar_pid(pid: int, plazo_s: float) -> None:
    if sys.platform == "win32":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_ulong)
        k.CloseHandle.argtypes = (ctypes.c_void_p,)
        h = k.OpenProcess(0x00100000, False, pid)   # SYNCHRONIZE
        if h:   # si no, ya se cerró
            k.WaitForSingleObject(h, int(plazo_s * 1000))
            k.CloseHandle(h)
        return
    fin = time.time() + plazo_s
    while time.time() < fin:
        try:
            os.kill(pid, 0)
        except OSError:
            return
        time.sleep(0.2)


def _es_enlace(ruta) -> bool:
    p = Path(ruta)
    return p.is_symlink() or p.is_junction()


def _quitar(ruta: str, hasta: float) -> bool:
    """Quita un archivo, una carpeta vacía o un enlace (nunca lo que hay al otro lado). Reintenta: Windows tarda en
    soltar los archivos de un programa que se acaba de cerrar."""
    while True:
        try:
            if os.path.isdir(ruta) and not os.path.islink(ruta):
                os.rmdir(ruta)      # también quita una unión sin tocar su destino
            else:
                os.unlink(ruta)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            try:
                if not _es_enlace(ruta):
                    os.chmod(ruta, stat.S_IWRITE | stat.S_IREAD)
            except OSError:
                pass
            if time.time() >= hasta:
                return False
            time.sleep(0.2)


def _vaciar(carpeta: str, hasta: float, quedan: list[str], dejar: tuple[str, ...] = ()) -> None:
    """Borra lo que hay adentro, menos `dejar` y las carpetas que lo contienen."""
    try:
        with os.scandir(carpeta) as it:
            dentro = [(e.path, e.is_dir(follow_symlinks=False) and not e.is_junction()) for e in it]
    except OSError:
        quedan.append(carpeta)
        return
    for ruta, es_carpeta in dentro:
        antes = len(quedan)
        if ruta in dejar:
            continue
        if es_carpeta:
            _vaciar(ruta, hasta, quedan, dejar)
            if any(d.startswith(ruta + os.sep) for d in dejar):
                continue
        if len(quedan) == antes and not _quitar(ruta, hasta):
            quedan.append(ruta)


def _comprobar(raiz: Path) -> None:
    """Se niega si esa carpeta no es la del programa o si adentro vive la persona."""
    r = raiz.resolve()
    if not (raiz / MARCA).is_file():
        raise ValueError(f"«{raiz}» no es la carpeta de Explicador Studio: no se borró nada.")
    if r == Path(r.anchor) or r == Path.home().resolve() or r in Path.home().resolve().parents:
        raise ValueError(f"«{raiz}» contiene tu carpeta de usuario: no se borró nada.")


def borrar(raiz: Path, atajos: list[Path], esperar_pid: int | None, plazo_s: float = 60, plazo_ventana_s: float = 1800) -> list[str]:
    """Borra la carpeta del programa y sus atajos; devuelve lo que no pudo borrar. No entra en enlaces ni uniones.
    La ventana del programa es un navegador que usa una carpeta de aquí: se espera a que la persona la cierre. La marca
    se va de última, para que se pueda volver a intentar si algo quedó."""
    raiz = Path(raiz)
    _comprobar(raiz)
    if esperar_pid:
        _esperar_pid(esperar_pid, plazo_s)
    hasta, quedan = time.time() + plazo_s, []
    for a in map(Path, atajos):
        if a.suffix.lower() == ".lnk" and not _quitar(str(a), hasta):
            quedan.append(str(a))
    if not _es_enlace(raiz):
        ventana, marca = raiz / "ventana", raiz / MARCA
        _vaciar(str(raiz), hasta, quedan, (str(ventana), str(marca)))
        if _es_enlace(ventana) or not ventana.exists():
            _quitar(str(ventana), hasta)
        elif _quitar(str(ventana / "lockfile"), time.time() + plazo_ventana_s):   # el navegador lo suelta al cerrarse
            hasta = time.time() + max(plazo_s, 5)
            _vaciar(str(ventana), hasta, quedan)
            if not _quitar(str(ventana), hasta):
                quedan.append(str(ventana))
        else:
            quedan.append(str(ventana / "lockfile"))
        if not [q for q in quedan if not q.lower().endswith(".lnk")]:
            _vaciar(str(raiz), hasta, quedan)
    if not [q for q in quedan if not q.lower().endswith(".lnk")] and not _quitar(str(raiz), hasta):
        quedan.append(str(raiz))
    return quedan


# --- desde el programa ----------------------------------------------------------------------------------------------

def atajos_de(raiz: Path) -> list[str]:
    """Los atajos que creó el instalador (los anota en atajos.json)."""
    try:
        d = json.loads((Path(raiz) / "atajos.json").read_text("utf-8-sig"))
        return [str(a) for a in d["atajos"]]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _dentro(p: Path, raiz: Path) -> bool:
    return Path(p).resolve().is_relative_to(Path(raiz).resolve())


def _no_se_puede(cfg) -> str | None:
    raiz = Path(cfg.programa)
    if not (raiz / MARCA).is_file():
        return "Esta copia no la puso el instalador: no hay nada que desinstalar."
    if _dentro(sys._base_executable, raiz):
        return f"No puedo desinstalar desde aquí: borra la carpeta {raiz} a mano."
    if _dentro(cfg.datos, raiz):
        return f"Tus videos están dentro de la carpeta del programa ({cfg.datos}). Muévelos a otro lado antes de desinstalar."
    return None


def lanzar(cfg) -> None:
    """Deja corriendo, sin ventana, la copia que borra la carpeta en cuanto este programa se cierre."""
    temp = Path(tempfile.gettempdir())
    copia = temp / "explicador-desinstalar.py"
    shutil.copyfile(__file__, copia)
    base = Path(sys._base_executable)
    sin_consola = base.with_name("pythonw.exe")
    extra = {"creationflags": SIN_VENTANA} if sys.platform == "win32" else {"start_new_session": True}
    orden = [str(sin_consola if sin_consola.exists() else base), str(copia), "--raiz", str(cfg.programa),
             "--esperar", str(os.getpid())]
    if atajos := atajos_de(cfg.programa):
        orden += ["--atajos", *atajos]
    subprocess.Popen(orden, cwd=str(temp), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, close_fds=True, **extra)


def rutas():
    """Las rutas del servidor. Se arman aparte para que este archivo funcione suelto, sin FastAPI."""
    from fastapi import APIRouter, Request
    from fastapi.responses import JSONResponse

    router = APIRouter()

    @router.get("/api/desinstalar")
    def ver(request: Request):
        cfg = request.app.state.cfg
        return {"borra": [str(cfg.programa), *atajos_de(cfg.programa)], "deja": [str(cfg.datos)],
                "impedimento": _no_se_puede(cfg),
                "explicacion": "Borra el programa, los motores y los modelos que bajó. Tus videos, voces y ajustes se quedan. "
                               "Claude Code y uv también se quedan: los usan otros programas."}

    @router.post("/api/desinstalar")
    def desinstalar(request: Request, datos: dict):
        s = request.app.state
        if datos.get("confirmar") is not True:
            return JSONResponse({"mensaje": "Confirma que quieres desinstalar."}, 422)
        if s.cola is not None and s.cola.ocupada():
            return JSONResponse({"mensaje": OCUPADO}, 409)
        if motivo := _no_se_puede(s.cfg):
            return JSONResponse({"mensaje": motivo}, 409)
        lanzar(s.cfg)
        s.cerrar()
        return {"ok": True}

    return router


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description="Desinstala Explicador Studio")
    p.add_argument("--raiz", required=True, type=Path)
    p.add_argument("--atajos", nargs="*", default=[], type=Path)
    p.add_argument("--esperar", type=int)
    a = p.parse_args(argv)
    with open(Path(tempfile.gettempdir()) / "explicador-desinstalar.log", "w", encoding="utf-8") as reg:
        try:
            quedan = borrar(a.raiz, a.atajos, a.esperar)
        except ValueError as e:
            reg.write(f"{e}\n")
            return 1
        reg.write("\n".join(["No se pudo borrar:", *quedan]) if quedan else "Explicador Studio se desinstaló.")
        reg.write("\n")
    return 1 if quedan else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
