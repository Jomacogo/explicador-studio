"""Puente con Claude Code: la única parte del programa que no corre en el PC.

Cada encargo lanza `claude -p` en la carpeta del video, con las herramientas encerradas (`--restricted`, sin MCP,
sin permisos saltados) y el pedido por la entrada estándar. Se lee su salida stream-json línea a línea.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

HERRAMIENTAS = ("Read", "Write", "Edit", "Glob", "Grep", "WebSearch", "WebFetch")
# Lo que puede hacer sin preguntar (con dontAsk, lo demás se niega): leer y buscar, y escribir solo guion.yaml.
# Una regla Edit vale para todas las herramientas que escriben archivos.
PERMITIDAS = ("Read", "Glob", "Grep", "WebSearch", "WebFetch", "Edit(./guion.yaml)")
# Lo que Claude Code leería al empezar en la carpeta del video: nadie lo pone ahí a propósito, así que se quita.
CAJA = ("CLAUDE.md", "CLAUDE.local.md", ".claude")
SIN_VENTANA = 0x08000000  # CREATE_NO_WINDOW
NO_INSTALADO = "Claude Code no está instalado en este equipo."
SIN_SESION = "Claude Code no tiene la sesión iniciada."
VIEJO = "Tu Claude Code es muy viejo: actualízalo para usarlo aquí."
CACHE_S = 60
_CACHE: dict[tuple[str, ...], tuple[float, dict]] = {}
IMAGENES = (".jpg", ".jpeg", ".png", ".webp", ".gif")
MESES = {m: k for k, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


@dataclass
class Resultado:
    sesion: str | None
    texto: str
    datos: dict | None
    error: str | None


class LimiteDeUso(Exception):
    """Se acabó la cuota de Claude; `hasta` es cuándo vuelve (epoch) si Claude lo dijo."""

    def __init__(self, hasta: float | None, texto: str = ""):
        super().__init__(texto or "límite de uso")
        self.hasta = hasta


class SesionPerdida(Exception):
    """La sesión que se quiso retomar ya no existe."""


def _extra() -> dict:
    return {"creationflags": SIN_VENTANA} if sys.platform == "win32" else {"start_new_session": True}


def exe_claude() -> list[str] | None:
    """El Claude Code a usar: EXPLICADOR_CLAUDE (lista JSON), el del PATH o el del instalador nativo."""
    if v := os.environ.get("EXPLICADOR_CLAUDE"):
        return json.loads(v)
    if w := shutil.which("claude"):
        return [w]
    for nombre in ("claude.exe", "claude"):
        nativo = Path.home() / ".local" / "bin" / nombre
        if nativo.is_file():
            return [str(nativo)]
    return None


def _salida(exe: list[str], *args: str) -> str | None:
    try:
        r = subprocess.run([*exe, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=30, **_extra())
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def estado(exe: list[str] | None, fresco: bool = False) -> dict:
    """¿Está Claude Code instalado, con sesión y con lo que este programa necesita?"""
    if not exe:
        return {"listo": False, "instalado": False, "sesion": False, "version": None, "mensaje": NO_INSTALADO}
    clave = tuple(exe)
    if not fresco and (c := _CACHE.get(clave)) and time.time() - c[0] < CACHE_S:
        return c[1]
    e = {"listo": False, "instalado": False, "sesion": False, "version": None, "mensaje": NO_INSTALADO}
    v = _salida(exe, "--version")
    if v is not None:
        m = re.search(r"\d+\.\d+\.\d+", v)
        e.update(instalado=True, version=m[0] if m else v.strip() or None)
        try:
            e["sesion"] = bool(json.loads(_salida(exe, "auth", "status") or "{}").get("loggedIn"))
        except (ValueError, AttributeError):
            e["sesion"] = False
        if "--restricted" not in (_salida(exe, "--help") or ""):
            e["mensaje"] = VIEJO
        elif not e["sesion"]:
            e["mensaje"] = SIN_SESION
        else:
            e.update(listo=True, mensaje=None)
    _CACHE[clave] = (time.time(), e)
    return e


def argumentos(instrucciones: Path, sesion: str | None = None, esquema: dict | None = None,
               modelo: str | None = None) -> list[str]:
    """Los argumentos de siempre (ver Global Constraints del plan 3); el pedido va por la entrada estándar."""
    a = ["-p", "--output-format", "stream-json", "--verbose", "--restricted", "--strict-mcp-config",
         "--tools", ",".join(HERRAMIENTAS), "--allowedTools", *PERMITIDAS, "--permission-mode", "dontAsk",
         "--append-system-prompt-file", str(instrucciones)]
    if sesion:
        a += ["--resume", sesion]
    if esquema is not None:
        a += ["--json-schema", json.dumps(esquema, ensure_ascii=False)]
    if modelo:
        a += ["--model", modelo]
    return a


def buscar_limite(texto: str, ahora: datetime) -> tuple[bool, float | None]:
    """¿El texto es el aviso de cuota agotada? y, si lo dice, cuándo vuelve (epoch; la hora se toma como local)."""
    if not re.search(r"limit reached|hit your .*limit", texto, re.I):
        return False, None
    if m := re.search(r"\|(\d{9,})", texto):
        return True, float(m[1])
    r = re.search(r"resets?\b(.*)", texto, re.I)
    if not r:
        return True, None
    resto = r[1]
    h = re.search(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)\b", resto, re.I)
    if not h:
        return True, None
    hora = int(h[1]) % 12 + (12 if h[3].lower() == "pm" else 0)
    dia = ahora
    if f := re.search(r"\b([a-z]{3})[a-z]*\.?\s+(\d{1,2})\b", resto[:h.start()], re.I):
        if f[1].lower() in MESES:
            dia = ahora.replace(month=MESES[f[1].lower()], day=int(f[2]))
            if dia.date() < ahora.date():
                dia = dia.replace(year=ahora.year + 1)
    cuando = dia.replace(hour=hora, minute=int(h[2] or 0), second=0, microsecond=0)
    if cuando <= ahora:
        cuando += timedelta(days=1)
    return True, cuando.timestamp()


def avance_de(evento: dict) -> str | None:
    """Una línea para la pantalla con lo que está haciendo Claude, o None."""
    if evento.get("type") != "assistant":
        return None
    for c in (evento.get("message") or {}).get("content") or []:
        if not isinstance(c, dict) or c.get("type") != "tool_use":
            continue
        n, i = c.get("name"), c.get("input") or {}
        nombre = Path(str(i.get("file_path", ""))).name
        if n == "Read":
            return f"Mirando {nombre}" if nombre.lower().endswith(IMAGENES) else f"Leyendo {nombre}"
        if n in ("Write", "Edit"):
            return f"Escribiendo {nombre}"
        if n == "WebSearch":
            return f"Buscando en internet: {i.get('query', '')}".rstrip(": ")
        if n == "WebFetch":
            return "Leyendo una página de internet"
        if n in ("Glob", "Grep"):
            return "Buscando en la carpeta del video"
    return None


def _datos(ev: dict) -> dict | None:
    if isinstance(ev.get("structured_output"), dict):
        return ev["structured_output"]
    t = str(ev.get("result") or "").strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    for intento in (t, t[t.find("{"): t.rfind("}") + 1] if "{" in t else ""):
        try:
            d = json.loads(intento)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d
    return None


def _fallo(texto: str) -> None:
    hay, hasta = buscar_limite(texto, datetime.now())
    if hay:
        raise LimiteDeUso(hasta, texto)
    if "No conversation found" in texto:
        raise SesionPerdida(texto)


def vaciar_caja(carpeta: Path) -> None:
    """Quita de la carpeta del video lo que Claude Code cargaría como instrucciones o ajustes (p. ej. un CLAUDE.md
    que escribió Claude tras leer una página con instrucciones escondidas)."""
    for n in CAJA:
        f = carpeta / n
        if f.is_dir() and not f.is_symlink():
            shutil.rmtree(f, ignore_errors=True)
        elif f.exists() or f.is_symlink():
            f.unlink(missing_ok=True)


def correr(exe: list[str], carpeta: Path, args: list[str], pedido: str, registro: Path,
           al_avance: Callable[[str], None] | None = None,
           al_proceso: Callable[[subprocess.Popen], None] | None = None) -> Resultado:
    """Un encargo: lanza Claude en `carpeta`, le pasa `pedido` y lee su respuesta (guardándola en `registro`)."""
    registro.parent.mkdir(parents=True, exist_ok=True)
    vaciar_caja(carpeta)
    proc = subprocess.Popen([*exe, *args], cwd=str(carpeta), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, **_extra())
    if al_proceso:
        al_proceso(proc)
    try:
        proc.stdin.write(pedido.encode("utf-8"))
        proc.stdin.close()
    except OSError:
        pass
    sesion, final, ultima = None, None, ""
    with open(registro, "a", encoding="utf-8") as reg:
        for crudo in proc.stdout:
            linea = crudo.decode("utf-8", "replace").strip()
            if not linea:
                continue
            ultima = linea
            try:
                ev = json.loads(linea)
            except ValueError:
                ev = None
            if not isinstance(ev, dict):
                reg.write(json.dumps({"type": "texto", "texto": linea}, ensure_ascii=False) + "\n")
                continue
            reg.write(linea + "\n")
            reg.flush()
            sesion = ev.get("session_id") or sesion
            if ev.get("type") == "result":
                final = ev
            elif al_avance and (a := avance_de(ev)):
                al_avance(a)
    codigo = proc.wait()
    if final is None:
        _fallo(ultima)
        return Resultado(sesion, "", None, ultima or f"Claude Code se cerró sin responder (código {codigo}).")
    texto = str(final.get("result") or "")
    if final.get("is_error"):
        _fallo(texto)
        _fallo(ultima)
        return Resultado(final.get("session_id") or sesion, texto, None, texto or "Claude Code respondió con un error.")
    return Resultado(final.get("session_id") or sesion, texto, _datos(final), None)


class InicioSesion:
    """`claude auth login` sin ventanas: Claude abre el navegador y aquí se lee el enlace y se le pasa el código.

    El programa nunca ve la contraseña: la persona entra en la página de Claude, y quien guarda la sesión es Claude Code.
    """

    PLAZO_S = 600.0
    NADA = {"estado": "nada", "url": None, "pide_codigo": False, "mensaje": None}

    def __init__(self):
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._e = dict(self.NADA)
        self._texto, self._desde = "", 0   # lo que dijo Claude, y desde dónde mirar tras pegar un código

    def estado(self) -> dict:
        with self._lock:
            return dict(self._e)

    def empezar(self, exe: list[str]) -> dict:
        with self._lock:
            if self._proc is not None:   # ya hay uno esperando: no se abre otro navegador
                return dict(self._e)
            self._texto, self._desde = "", 0
            try:
                self._proc = subprocess.Popen([*exe, "auth", "login", "--claudeai"], stdin=subprocess.PIPE,
                                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **_extra())
            except OSError as e:
                self._e = {**self.NADA, "estado": "error", "mensaje": f"No se pudo abrir Claude Code: {e}"}
                return dict(self._e)
            self._e = {**self.NADA, "estado": "esperando"}
            threading.Thread(target=self._leer, args=(self._proc, list(exe)), daemon=True).start()
            reloj = threading.Timer(self.PLAZO_S, self._vencer, args=(self._proc,))
            reloj.daemon = True
            reloj.start()
            return dict(self._e)

    def codigo(self, texto: str) -> bool:
        """Le pasa a Claude el código que la persona copió de la página; False si ya no lo está esperando."""
        limpio = "".join(texto.split())
        with self._lock:
            if self._proc is None or not limpio:
                return False
            self._desde, self._e["pide_codigo"] = len(self._texto), False
            try:
                self._proc.stdin.write((limpio + "\n").encode("utf-8"))
                self._proc.stdin.flush()
            except OSError:
                return False
            return True

    def cancelar(self) -> None:
        self._cerrar(None, dict(self.NADA))

    def _vencer(self, proc: subprocess.Popen) -> None:
        self._cerrar(proc, {**self.NADA, "estado": "error",
                            "mensaje": "Se acabó el tiempo para entrar. Vuelve a darle a «Iniciar sesión»."})

    def _cerrar(self, proc: subprocess.Popen | None, e: dict) -> None:
        """Deja el estado `e` y cierra el programa (solo si sigue siendo `proc`, cuando se dice cuál)."""
        with self._lock:
            if proc is not None and self._proc is not proc:
                return
            vivo, self._proc, self._e = self._proc, None, e
        if vivo is not None:
            from app.trabajos import _matar_arbol
            _matar_arbol(vivo)

    def _leer(self, proc: subprocess.Popen, exe: list[str]) -> None:
        # por trozos y no por líneas: la pregunta del código se queda esperando en la misma línea
        while trozo := proc.stdout.read1(4096):
            with self._lock:
                if self._proc is not proc:
                    break
                self._texto += re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", trozo.decode("utf-8", "replace"))
                if m := re.search(r"https://\S+", self._texto):
                    self._e["url"] = m[0]
                ultima = self._ultima()
                self._e["pide_codigo"] = "code" in ultima.lower() and "://" not in ultima and ultima.endswith((">", ":"))
        bien = proc.wait() == 0
        with self._lock:
            if self._proc is not proc:
                return
            ultima = self._ultima()
        _CACHE.clear()
        if bien and estado(exe, fresco=True)["sesion"]:
            e = {**self.NADA, "estado": "listo"}
        else:
            detalle = f" Claude respondió: {ultima}" if ultima and "://" not in ultima else ""
            e = {**self.NADA, "estado": "error", "mensaje": "No se pudo iniciar la sesión." + detalle}
        with self._lock:
            if self._proc is proc:
                self._proc, self._e = None, e

    def _ultima(self) -> str:
        return next((x.strip() for x in reversed(self._texto[self._desde:].splitlines()) if x.strip()), "")


# --- rutas ---------------------------------------------------------------------------------------

router = APIRouter()


@router.get("/api/claude/estado")
def ver_estado(fresco: int = 0):
    return estado(exe_claude(), fresco=bool(fresco))


class Codigo(BaseModel):
    codigo: str


@router.post("/api/claude/iniciar-sesion")
def iniciar_sesion(request: Request):
    exe = exe_claude()
    if not exe:
        return JSONResponse({"mensaje": NO_INSTALADO}, 409)
    return request.app.state.inicio_claude.empezar(exe)


@router.get("/api/claude/iniciar-sesion")
def ver_inicio(request: Request):
    return request.app.state.inicio_claude.estado()


@router.post("/api/claude/codigo")
def poner_codigo(request: Request, datos: Codigo):
    if not request.app.state.inicio_claude.codigo(datos.codigo):
        return JSONResponse({"mensaje": "Claude ya no está esperando un código. Vuelve a darle a «Iniciar sesión»."}, 409)
    return request.app.state.inicio_claude.estado()


@router.post("/api/claude/cancelar-sesion")
def cancelar_sesion(request: Request):
    request.app.state.inicio_claude.cancelar()
    return request.app.state.inicio_claude.estado()
