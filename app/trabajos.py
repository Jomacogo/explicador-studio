"""Cola de trabajos: uno a la vez, en orden de llegada, cada paso como proceso aparte del motor.

El servidor nunca dibuja ni graba en su propio proceso: lanza `python -u -m motor <paso> <carpeta> …`,
lee su salida para el avance (`Progreso`), la guarda en `<carpeta>/trabajo/registro/` y avisa por
eventos. Cancelar mata el árbol entero del motor (abre ComfyUI y el motor de voz como hijos).
"""
from __future__ import annotations

import asyncio
import getpass
import json
import logging
import os
import platform
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from app import VERSION, estimar, proyectos
from app import claude as mclaude
from app.progreso import Progreso
from motor.config import Config, recargar

RAIZ = Path(__file__).resolve().parent.parent
TIPOS = ("dibujos", "otros", "voz", "revisar", "listo", "todo", "auto", "cambio", "sacar_shorts", "instalar")
INSTALABLES = ("dibujos", "voz", "montaje", "claude")
CON_CLAUDE = ("auto", "cambio", "sacar_shorts")
VIVOS = ("en_cola", "corriendo")
SIN_VENTANA = 0x08000000  # CREATE_NO_WINDOW: que no salten consolas en Windows
log = logging.getLogger("explicador.cola")


class Ocupado(Exception):
    """Ese video ya tiene un trabajo en cola o corriendo."""


@dataclass
class Trabajo:
    id: str
    proyecto: str
    tipo: str
    estado: str = "en_cola"
    progreso: dict | None = None
    mensaje: str | None = None
    inicio: float | None = None
    fin: float | None = None
    estimado_s: int = 0
    registro: Path | None = None
    opciones: dict = field(default_factory=dict)
    fases: list = field(default_factory=list, repr=False)
    reanudar_en: float | None = None
    intactos: tuple[str, int] | None = field(default=None, repr=False)   # al sacar shorts: (guion de antes, cuántos nuevos)
    _cola: Cola | None = field(default=None, repr=False, compare=False)
    _fase_inicio: float = 0.0
    _fase_hecho0: int = 0
    _ultimo_aviso: float = 0.0

    def restante_s(self, ahora: float | None = None) -> int | None:
        if self.estado == "en_cola":
            return self.estimado_s or None
        if self.estado != "corriendo" or self.inicio is None:
            return None
        ahora = ahora or time.time()
        p = self.progreso
        nombres = [f for f, _ in self.fases]
        if p and p["fase"] in nombres:
            r = estimar.restante(self._fase_inicio, p["hecho"] - self._fase_hecho0, p["total"] - self._fase_hecho0, ahora)
            if r is not None:
                return r + sum(s for _, s in self.fases[nombres.index(p["fase"]) + 1:])
        if not self.estimado_s:   # una instalación: no se sabe cuánto hasta que empieza a bajar
            return None
        return max(0, self.estimado_s - round(ahora - self.inicio))

    def dict(self) -> dict:
        return {"id": self.id, "proyecto": self.proyecto, "tipo": self.tipo, "que": self.opciones.get("que"), "estado": self.estado,
                "progreso": self.progreso, "mensaje": self.mensaje, "inicio": self.inicio, "fin": self.fin,
                "estimado_s": self.estimado_s, "restante_s": self.restante_s(),
                "posicion": self._cola.posicion(self) if self._cola else None,
                "fases": [f for f, _ in self.fases], "reanudar_en": self.reanudar_en}


def ordenes(tipo: str, c: Path, opciones: dict, semillas: tuple[int, ...] = (11, 12)) -> list[list[str]]:
    """Las órdenes del motor de cada tipo de trabajo, sin el motor delante ni --estilo.
    `semillas`: los candidatos de cada dibujo (perfiles.semillas del nivel elegido).
    `opciones["tipo"] == "short"`: el video es solo un short, sin largo ni miniatura."""
    C = str(c)
    solo_short = opciones.get("tipo") == "short"
    if tipo == "dibujos":
        return [["dibujos", C, *map(str, semillas)]] + ([] if solo_short else [["miniatura", C]])
    if tipo == "otros":
        return [["dibujos", C, *map(str, opciones["semillas"]), "--solo", ",".join(opciones["nombres"])]]
    if tipo in ("voz", "revisar", "todo", "miniatura"):
        return [[tipo, C]]
    if tipo == "listo" and solo_short:
        return [["shorts", C], ["paquetes", C]]
    if tipo == "listo":
        from app import revision
        hay = (c / "miniatura.png").exists() and not revision.miniatura_vieja(c)   # si cambió su texto, se rehace
        return ([] if hay else [["miniatura", C]]) + [["largo", C], ["shorts", C], ["paquetes", C]]
    raise ValueError(f"tipo de trabajo «{tipo}» desconocido")


def _matar_arbol(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=SIN_VENTANA)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass


def _python_con_consola() -> str:
    """El python del motor. Con pythonw (sin consola) cada ffmpeg o python que abre el motor sacaría su propia
    ventana; python.exe con CREATE_NO_WINDOW tiene una consola oculta que heredan sus hijos."""
    py = Path(sys.executable)
    if py.name.lower() == "pythonw.exe" and (consola := py.with_name("python.exe")).is_file():
        return str(consola)
    return sys.executable


class Cola:
    MARGEN_REANUDAR = 30  # segundos después de la hora en que vuelve la cuota de Claude
    ESPERA_MINIMA = 5.0  # nunca antes de esto, aunque la hora ya esté encima
    ESPERA_SIN_HORA = 15 * 60  # si la hora que dio Claude ya pasó y sigue sin cuota: 15 min, luego 30, 60, 120
    REINTENTOS_SIN_HORA = 4

    def __init__(self, cfg: Config, motor: list[str] | None = None, cwd: Path = RAIZ, claude: list[str] | None = None,
                 instalador: list[str] | None = None):
        self.cfg = cfg
        self.comprobar = motor is None   # con otro motor (las pruebas) no hace falta nada de Componentes
        self.instalador = list(instalador) if instalador else [_python_con_consola(), "-u", "-m", "motores.instalar"]
        self.claude = list(claude) if claude else None
        self._temporizadores: dict[str, threading.Timer] = {}
        self._sin_cuota: dict[str, int] = {}  # reintentos seguidos con la hora de la cuota ya pasada
        self.motor = list(motor) if motor else [_python_con_consola(), "-u", "-m", "motor"]
        self.cwd = cwd
        self._lock = threading.RLock()
        self._hay = threading.Condition(self._lock)
        self._todos: list[Trabajo] = []
        self._pendientes: deque[Trabajo] = deque()
        self._actual: Trabajo | None = None
        self._proc: subprocess.Popen | None = None
        self._oyentes: list[queue.Queue] = []
        self._apagada = False
        self._hilo = threading.Thread(target=self._correr, daemon=True, name="cola")
        self._hilo.start()

    # --- lo que usan las rutas -----------------------------------------------------------------
    def agregar(self, proyecto: str | None, tipo: str, opciones: dict | None = None, sola: bool = False) -> Trabajo:
        """`sola`: lo pone el temporizador de una pausa; si no, lo pidió la persona y la pausa deja de seguir sola.
        «instalar» no es de ningún video: va con proyecto None y {"que": "dibujos"|"voz"|"montaje"|"claude", …}."""
        if tipo not in TIPOS:
            raise ValueError(f"tipo de trabajo «{tipo}» desconocido")
        opciones = dict(opciones or {})
        if tipo == "instalar":
            return self._agregar_instalacion(opciones)
        p = proyectos.leer(self.cfg, proyecto)  # NoExiste si no está
        if not p.get("estilo"):
            raise ValueError("Este video no tiene estilo; créalo desde Crear video.")
        if self.comprobar:
            from app import componentes
            if falta := componentes.que_falta(self.cfg, tipo):
                raise ValueError(falta)
        c = proyectos.carpeta(self.cfg, proyecto)
        if tipo in CON_CLAUDE:
            from app import automatico
            if tipo == "sacar_shorts":
                if opciones.get("cuantos") not in (1, 2, 3):
                    raise ValueError(automatico.CUANTOS)
                if motivo := automatico.no_se_puede_sacar(self.cfg, proyecto, opciones["cuantos"]):
                    raise ValueError(motivo)
            e = mclaude.estado(self.exe_claude())
            if not e["listo"]:
                raise ValueError(e["mensaje"])
            fases = (automatico.estimacion(self.cfg, proyecto) if tipo == "auto" else automatico.fases_cambio() if tipo == "cambio"
                     else automatico.fases_sacar(self.cfg, proyecto, opciones["cuantos"]))
        else:
            g = proyectos._json(c / "guion.json")
            g = g if isinstance(g, dict) else {}
            fases = estimar.fases(tipo, g, opciones, nivel=self.cfg.dibujos_calidad, voz=self.cfg.voz_modelo)
        sello = datetime.now().strftime("%Y%m%d-%H%M%S")
        with self._lock:
            if self._apagada:
                raise Ocupado("El programa se está cerrando.")
            if any(t.proyecto == proyecto and t.estado in VIVOS for t in self._todos):
                raise Ocupado("Este video ya tiene un trabajo en marcha.")
            if not sola:
                self._quitar_temporizador(proyecto)
                self._sin_cuota.pop(proyecto, None)
            return self._poner(proyecto, tipo, opciones, fases, c / "trabajo" / "registro", sello, tipo)

    def _agregar_instalacion(self, opciones: dict) -> Trabajo:
        que = opciones.get("que")
        if que not in INSTALABLES:
            raise ValueError("No sé instalar eso.")
        with self._lock:
            if self._apagada:
                raise Ocupado("El programa se está cerrando.")
            if any(t.tipo == "instalar" and t.opciones.get("que") == que and t.estado in VIVOS for t in self._todos):
                raise Ocupado("Eso ya se está instalando.")
            return self._poner("", "instalar", opciones, [("descarga", 0)], Path(self.cfg.datos) / "registro",
                               datetime.now().strftime("%Y%m%d-%H%M%S"), f"instalar_{que}")

    def _poner(self, proyecto: str, tipo: str, opciones: dict, fases: list, carpeta: Path, sello: str, nombre: str) -> Trabajo:
        """Lo deja al final de la cola, con un registro que no pise a otro (se llama con el candado puesto)."""
        registro = carpeta / f"{sello}_{nombre}.log"
        k = 1
        while registro.exists() or any(t.registro == registro for t in self._todos):
            k += 1
            registro = carpeta / f"{sello}-{k}_{nombre}.log"
        t = Trabajo(id=uuid.uuid4().hex[:10], proyecto=proyecto, tipo=tipo, opciones=opciones, fases=fases,
                    estimado_s=sum(s for _, s in fases), registro=registro, _cola=self)
        self._todos.append(t)
        self._pendientes.append(t)
        self._emitir(t)
        self._hay.notify_all()
        return t

    def cancelar(self, id: str) -> bool:
        with self._lock:
            t = next((x for x in self._todos if x.id == id), None)
            if t is not None and t.estado == "pausado":   # una pausa también se detiene: ya no sigue sola
                self._quitar_temporizador(t.proyecto)
                t.reanudar_en = None
                self._cambiar(t, "cancelado", "Cancelado.")
                pausada = t
            elif t is None or t.estado not in VIVOS:
                return False
            else:
                pausada = None
        if pausada is not None:
            proyectos.actualizar(self.cfg, pausada.proyecto, lambda p: _claude_de(p).update(pausa_hasta=None))
            return True
        with self._lock:
            if t.estado not in VIVOS:
                return False
            self._quitar_temporizador(t.proyecto)
            proc = self._proc if t is self._actual else None
            if t.estado == "en_cola":
                self._pendientes.remove(t)
                t.fin = time.time()
            self._cambiar(t, "cancelado", "Cancelado.")
        if proc is not None:
            _matar_arbol(proc)
        return True

    def lista(self) -> list[dict]:
        with self._lock:
            return [t.dict() for t in self._todos]

    def actual(self) -> Trabajo | None:
        return self._actual

    def de_proyecto(self, id: str) -> Trabajo | None:
        with self._lock:
            suyos = [t for t in self._todos if t.proyecto == id]
        return next((t for t in suyos if t.estado in VIVOS), suyos[-1] if suyos else None)

    def ocupada(self) -> bool:
        with self._lock:
            return self._actual is not None or bool(self._pendientes)

    def posicion(self, t: Trabajo) -> int | None:
        with self._lock:
            if t.estado == "corriendo":
                return 0
            if t.estado != "en_cola" or t not in self._pendientes:
                return None
            return list(self._pendientes).index(t) + (1 if self._actual is not None else 0)

    def escuchar(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=2000)
        with self._lock:
            self._oyentes.append(q)
        return q

    def dejar(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._oyentes:
                self._oyentes.remove(q)

    def apagar(self) -> None:
        """Cancela lo que haya (matando al motor) y espera a que termine el hilo de la cola."""
        with self._lock:
            self._apagada = True
            vivos = [t for t in self._todos if t.estado in VIVOS]
            for tm in self._temporizadores.values():
                tm.cancel()
            self._temporizadores.clear()
            self._hay.notify_all()
        for t in vivos:
            self.cancelar(t.id)
        if self._hilo.is_alive() and threading.current_thread() is not self._hilo:
            self._hilo.join(timeout=15)

    # --- por dentro ------------------------------------------------------------------------------
    def _emitir(self, t: Trabajo, d: dict | None = None) -> None:
        ev = {"tipo": "trabajo", "trabajo": d or t.dict()}
        for q in list(self._oyentes):
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def _cambiar(self, t: Trabajo, estado: str, mensaje: str | None = None) -> None:
        """Avisa con el estado nuevo antes de mostrarlo: quien ve el cambio ya tiene su evento en la cola."""
        with self._lock:
            if estado != "corriendo":
                t.fin = t.fin or time.time()
            t.mensaje = mensaje
            d = {**t.dict(), "estado": estado, "posicion": 0 if estado == "corriendo" else None,
                 "restante_s": None if estado != "corriendo" else t.estimado_s}
            self._emitir(t, d)
            t.estado = estado

    def _avance(self, t: Trabajo, p: Progreso) -> None:
        self._avance_dict(t, p.dict())

    def _avance_dict(self, t: Trabajo, d: dict) -> None:
        ahora = time.time()
        with self._lock:
            otra_fase = not t.progreso or d["fase"] != t.progreso.get("fase")
            if otra_fase or d["hecho"] < t.progreso.get("hecho", 0):
                t._fase_inicio, t._fase_hecho0 = ahora, d["hecho"]
            t.progreso = d
            if otra_fase or ahora - t._ultimo_aviso >= 0.25:  # como mucho 4 avisos por segundo, salvo al cambiar de fase
                t._ultimo_aviso = ahora
                self._emitir(t)

    def _correr(self) -> None:
        while True:
            with self._hay:
                while not self._pendientes and not self._apagada:
                    self._hay.wait()
                if self._apagada:
                    return
                t = self._pendientes.popleft()
                t.inicio = time.time()
                self._actual = t
                self._cambiar(t, "corriendo")
            try:
                self._ejecutar(t)
            except Exception as e:  # que una falla rara no tumbe la cola
                log.exception("trabajo %s", t.id)
                with self._lock:
                    if t.estado == "corriendo":
                        self._cambiar(t, "error", f"No se pudo hacer el trabajo: {e}")
            finally:
                with self._lock:
                    self._actual, self._proc = None, None

    def semillas(self) -> tuple[int, ...]:
        from motores import perfiles
        return perfiles.semillas(self.cfg.dibujos_calidad)

    # --- Claude --------------------------------------------------------------------------------------
    def exe_claude(self) -> list[str] | None:
        return self.claude or mclaude.exe_claude()

    def _claude(self, t: Trabajo, c: Path, e, fase: str, reg) -> mclaude.Resultado:
        """Un encargo a Claude con la sesión del video; lo anota en el registro del trabajo."""
        p = proyectos.leer(self.cfg, t.proyecto)
        sesion = (p.get("claude") or {}).get("sesion") if isinstance(p.get("claude"), dict) else None
        dc = c / "trabajo" / "claude"
        dc.mkdir(parents=True, exist_ok=True)
        n = 1
        while (dc / f"{e.nombre}_{n}.jsonl").exists():
            n += 1
        salida = dc / f"{e.nombre}_{n}.jsonl"
        reg.write(f"$ claude {e.nombre}  ({datetime.now():%H:%M:%S})\n")
        reg.flush()
        self._avance_dict(t, {"fase": fase, "hecho": 0, "total": 0, "texto": None})

        def avance(texto: str) -> None:
            reg.write(f"  {texto}\n")
            reg.flush()
            self._avance_dict(t, {"fase": fase, "hecho": 0, "total": 0, "texto": texto})

        def proceso(proc: subprocess.Popen) -> None:
            with self._lock:
                self._proc = proc
                cancelado = t.estado != "corriendo"
            if cancelado:
                _matar_arbol(proc)

        exe = self.exe_claude()
        if not exe:
            raise ValueError(mclaude.NO_INSTALADO)
        try:
            r = mclaude.correr(exe, c, mclaude.argumentos(e.instrucciones, sesion, e.esquema), e.pedido, salida, avance, proceso)
        except mclaude.SesionPerdida:
            if not sesion:
                raise
            reg.write("  La conversación anterior con Claude ya no existe: empiezo otra.\n")
            reg.flush()
            sesion = None
            r = mclaude.correr(exe, c, mclaude.argumentos(e.instrucciones, None, e.esquema), e.pedido, salida, avance, proceso)
        if r.sesion and r.sesion != sesion:
            proyectos.actualizar(self.cfg, t.proyecto, lambda q: _claude_de(q).update(sesion=r.sesion))
        if r.texto and not r.error:
            reg.write("  Claude: " + " ".join(r.texto.split())[:300] + "\n")
        elif r.error:
            reg.write("  Claude no terminó: " + " ".join(r.error.split())[:300] + "\n")
        reg.flush()
        return r

    def _quitar_temporizador(self, proyecto: str) -> None:
        with self._lock:
            if viejo := self._temporizadores.pop(proyecto, None):
                viejo.cancel()

    def programar(self, proyecto: str, hasta: float) -> float | None:
        """Vuelve a poner el trabajo automático de `proyecto` cuando vuelva la cuota (si el programa sigue abierto).
        Devuelve cuándo (epoch), o None si ya no lo intentará sola."""
        def seguir():
            with self._lock:
                self._temporizadores.pop(proyecto, None)
                ult = next((x for x in reversed(self._todos) if x.proyecto == proyecto), None)
                pausado = ult if ult is not None and ult.estado == "pausado" else None
            try:
                self.agregar(proyecto, "auto", sola=True)
            except Ocupado:   # la persona ya puso otro trabajo: manda ella
                self._ya_no_sigue(pausado, None)
            except (ValueError, KeyError) as e:
                self._ya_no_sigue(pausado, f"En pausa: se acabó la cuota de Claude. No pude seguir sola: {e}")

        ahora = time.time()
        with self._lock:
            if self._apagada:
                return None
            self._quitar_temporizador(proyecto)
            if hasta < ahora - 60:   # la hora que dio Claude pasó hace rato y sigue sin cuota: no reintentar cada pocos segundos
                k = self._sin_cuota.get(proyecto, 0)
                if k >= self.REINTENTOS_SIN_HORA:
                    return None
                self._sin_cuota[proyecto] = k + 1
                espera = self.ESPERA_SIN_HORA * 2 ** k
            else:
                espera = max(self.ESPERA_MINIMA, hasta + self.MARGEN_REANUDAR - ahora)
            tm = threading.Timer(espera, seguir)
            tm.daemon = True
            self._temporizadores[proyecto] = tm
            tm.start()
            return ahora + espera

    def _ya_no_sigue(self, t: Trabajo | None, mensaje: str | None) -> None:
        if t is None:
            return
        with self._lock:
            if t.estado != "pausado":
                return
            t.reanudar_en = None
            if mensaje:
                t.mensaje = mensaje
            self._emitir(t)


    def _entorno(self) -> dict:
        return {**os.environ, "EXPLICADOR_DATOS": str(self.cfg.datos), "EXPLICADOR_PROGRAMA": str(self.cfg.programa),
                "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}

    def _instalar(self, t: Trabajo) -> None:
        o = t.opciones
        orden = [o["que"]]
        for nombre in ("modelos", "hf", "tarjeta", "vram"):
            if o.get(nombre):
                orden += [f"--{nombre}", str(o[nombre])]
        t.registro.parent.mkdir(parents=True, exist_ok=True)
        with open(t.registro, "a", encoding="utf-8") as reg:
            bien = self._proceso(t, [*self.instalador, *orden], " ".join(["instalar", o["que"]]), reg, Progreso())
        recargar(self.cfg)   # el instalador anota en los ajustes dónde quedó cada cosa
        mclaude._CACHE.clear()
        with self._lock:
            if bien and t.estado == "corriendo":
                self._cambiar(t, "hecho")

    def _ejecutar(self, t: Trabajo) -> None:
        if t.tipo == "instalar":
            return self._instalar(t)
        c = proyectos.carpeta(self.cfg, t.proyecto)
        p = proyectos.leer(self.cfg, t.proyecto)
        estilo, opciones = p["estilo"], {**t.opciones, "tipo": "short"} if proyectos.es_short(p) else t.opciones
        t.registro.parent.mkdir(parents=True, exist_ok=True)
        prog = Progreso()
        with open(t.registro, "a", encoding="utf-8") as reg:
            if t.tipo in CON_CLAUDE:
                from app import automatico
                {"auto": automatico.correr, "cambio": automatico.cambiar,
                 "sacar_shorts": automatico.sacar_shorts}[t.tipo](self, t, c, reg, prog)
                return
            for orden in ordenes(t.tipo, c, opciones, semillas=self.semillas()):
                if t.estado != "corriendo":
                    return
                if not self._paso_motor(t, c, orden, estilo, reg, prog):
                    return
        if t.tipo in ("listo", "todo"):
            from app import automatico
            automatico.cerrar_shorts(self.cfg, t.proyecto)
        with self._lock:
            if t.estado == "corriendo":
                self._cambiar(t, "hecho")

    def _paso_motor(self, t: Trabajo, c: Path, orden: list[str], estilo: str, reg, prog: Progreso) -> bool:
        """Un paso del motor; False si falló (ya dejó el error en el trabajo) o si se canceló."""
        if not self._proceso(t, [*self.motor, *orden, "--estilo", estilo], " ".join(orden[:1] + orden[2:]), reg, prog):
            return False
        if orden[0] in ("miniatura", "todo"):
            from app import revision
            revision.anotar_miniatura(c, solo_si_falta=orden[0] == "todo")
        return True

    def _proceso(self, t: Trabajo, cmd: list[str], titulo: str, reg, prog: Progreso) -> bool:
        """Corre un programa, lee su avance y lo anota; False si falló (deja el error en el trabajo) o si se canceló."""
        extra = {"creationflags": SIN_VENTANA} if sys.platform == "win32" else {"start_new_session": True}
        reg.write(f"$ {titulo}  ({datetime.now():%H:%M:%S})\n")
        reg.flush()
        proc = subprocess.Popen(cmd, cwd=str(self.cwd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                env=self._entorno(), **extra)
        with self._lock:
            self._proc = proc
            cancelado = t.estado != "corriendo"
        if cancelado:
            _matar_arbol(proc)
        ultima: list[str] = []

        def leer():
            for linea in proc.stdout:
                linea = linea.rstrip("\r\n")
                reg.write(linea + "\n")
                reg.flush()
                if linea.strip():
                    ultima[:] = [linea.strip()]
                if prog.linea(linea):
                    self._avance(t, prog)

        lector = threading.Thread(target=leer, daemon=True)
        lector.start()
        codigo = proc.wait()
        lector.join(timeout=5)  # si un nieto se quedó con la salida abierta, no esperar por él
        with self._lock:
            if t.estado != "corriendo":
                return False
            if codigo != 0:
                self._cambiar(t, "error", ultima[0] if ultima else f"El motor terminó con código {codigo}.")
                return False
        return True


def _claude_de(p: dict) -> dict:
    """La parte «claude» de proyecto.json (la crea si falta)."""
    if not isinstance(p.get("claude"), dict):
        p["claude"] = {}
    return p["claude"]


def _sin_ruta(texto: str, ruta: str, en_su_lugar: str) -> str:
    for v in sorted({ruta, ruta.replace("\\", "/"), ruta.replace("\\", "\\\\")}, key=len, reverse=True):
        texto = re.sub(re.escape(v), en_su_lugar.replace("\\", "\\\\"), texto, flags=re.IGNORECASE)
    return texto


def _sin_datos_personales(texto: str, cfg: Config | None = None) -> str:
    if cfg is not None:  # pueden estar fuera de la carpeta de usuario y llevar el nombre de la persona
        texto = _sin_ruta(texto, str(cfg.datos), "<datos>")
        texto = _sin_ruta(texto, str(cfg.programa), "<programa>")
    texto = _sin_ruta(texto, str(Path.home()), "~")
    usuario = getpass.getuser()
    if usuario:
        texto = re.sub(rf"(?<![A-Za-z0-9]){re.escape(usuario)}(?![A-Za-z0-9])", "<usuario>", texto, flags=re.IGNORECASE)
    return texto


def _cola_registro(t: Trabajo, n: int) -> list[str]:
    try:
        return t.registro.read_text("utf-8", errors="replace").splitlines()[-n:]
    except (OSError, AttributeError):
        return []


def informe(t: Trabajo) -> str:
    texto = "\n".join([
        f"Explicador Studio {VERSION}",
        f"Sistema: {platform.platform()} · Python {platform.python_version()}",
        f"Trabajo: {t.tipo} · estado: {t.estado}",
        f"Mensaje: {t.mensaje or '-'}",
        "",
        "Últimas líneas del registro:",
        *_cola_registro(t, 60),
    ])
    return _sin_datos_personales(texto, t._cola.cfg if t._cola is not None else None)


async def eventos_sse(cola: Cola, desconectado: Callable[[], Awaitable[bool]], saliendo: Callable[[], bool]):
    """Eventos para la pantalla: primero la lista, luego cada cambio; `: ping` cada 15 s."""
    q = cola.escuchar()
    try:
        yield "data: " + json.dumps({"tipo": "lista", "trabajos": cola.lista()}, ensure_ascii=False) + "\n\n"
        ultimo = time.monotonic()
        while True:
            if saliendo() or await desconectado():
                return
            try:
                ev = await asyncio.to_thread(q.get, True, 1.0)
            except queue.Empty:
                if time.monotonic() - ultimo >= 15:
                    ultimo = time.monotonic()
                    yield ": ping\n\n"
                continue
            ultimo = time.monotonic()
            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
    finally:
        cola.dejar(q)


# --- rutas ---------------------------------------------------------------------------------------

router = APIRouter()


class Pedido(BaseModel):
    tipo: str
    nombres: list[str] | None = None


def _trabajo(request: Request, tid: str) -> Trabajo:
    cola: Cola = request.app.state.cola
    with cola._lock:
        t = next((x for x in cola._todos if x.id == tid), None)
    if t is None:
        raise proyectos.NoExiste("Ese trabajo no existe.")
    return t


def opciones_de(request: Request, id: str, pedido: Pedido) -> dict:
    """«otros»: los nombres pedidos y dos semillas nuevas (siguientes a las del primer nombre)."""
    if pedido.tipo != "otros":
        return {}
    from app import elegir
    cands = {d["nombre"]: [c["semilla"] for c in d["candidatos"]] for d in elegir.lista(request.app.state.cfg, id)}
    nombres = [n for n in (pedido.nombres or []) if n]
    if not nombres:
        raise ValueError("Elige qué dibujo quieres volver a pedir.")
    for n in nombres:
        if n not in cands:
            raise ValueError(f"No existe el dibujo «{n}».")
    return {"nombres": nombres, "semillas": elegir.semillas_nuevas(cands[nombres[0]])}


@router.get("/api/proyectos/{id}/estimados")
def estimados(request: Request, id: str):
    """Segundos que tardaría cada paso con el guion revisado ({} si todavía no hay guion.json)."""
    g = proyectos._json(proyectos.carpeta(request.app.state.cfg, id) / "guion.json")
    if not isinstance(g, dict):
        return {}
    try:
        cfg = request.app.state.cfg
        return {t: estimar.segundos(t, g, nivel=cfg.dibujos_calidad, voz=cfg.voz_modelo)
                for t in ("dibujos", "voz", "revisar", "listo", "todo")}
    except (KeyError, TypeError, AttributeError):
        return {}


@router.post("/api/proyectos/{id}/trabajos", status_code=202)
def lanzar(request: Request, id: str, pedido: Pedido):
    cola: Cola = request.app.state.cola
    try:
        t = cola.agregar(id, pedido.tipo, opciones_de(request, id, pedido))
    except Ocupado:
        return JSONResponse({"mensaje": "Este video ya tiene un trabajo en marcha."}, 409)
    except (ValueError, KeyError) as e:
        if isinstance(e, proyectos.NoExiste):
            raise
        return JSONResponse({"mensaje": str(e)}, 422)
    return t.dict()


@router.get("/api/trabajos")
def trabajos(request: Request):
    return request.app.state.cola.lista()


@router.delete("/api/trabajos/{tid}")
def cancelar(request: Request, tid: str):
    t = _trabajo(request, tid)
    return {"cancelado": request.app.state.cola.cancelar(t.id)}


@router.get("/api/trabajos/{tid}/registro")
def registro(request: Request, tid: str):
    return PlainTextResponse("\n".join(_cola_registro(_trabajo(request, tid), 300)))


@router.get("/api/trabajos/{tid}/informe")
def ver_informe(request: Request, tid: str):
    return PlainTextResponse(informe(_trabajo(request, tid)))


@router.get("/api/eventos")
async def eventos(request: Request):
    gen = eventos_sse(request.app.state.cola, request.is_disconnected, lambda: request.app.state.saliendo)
    return StreamingResponse(gen, media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
