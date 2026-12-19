"""Servidor local: solo escucha en 127.0.0.1 y solo atiende a quien trae la ficha de sesión.

La guardia revisa, en este orden:
1. `Host` debe ser `127.0.0.1:<puerto>` o `localhost:<puerto>` (400): frena que una página
   ajena apunte su dominio a 127.0.0.1 y hable con el programa.
2. Si llega `Origin`, debe ser el propio (403).
3. La cookie `ficha_<puerto>` (401). La ficha llega una vez en `/?t=<ficha>` (lo abre el
   lanzador); el servidor la cambia por la cookie y redirige a `/`.
"""
from __future__ import annotations

import secrets
from pathlib import Path
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from pydantic import BaseModel
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import cookie_parser

from app import VERSION, ajustes, archivos, automatico, biblioteca, claude, componentes, desinstalar, elegir, guiones, proyectos, revision, sistema, trabajos
from app.proyectos import NoExiste
from motor.config import Config

from app.trabajos import Cola

RAIZ = Path(__file__).resolve().parent.parent
DIST = RAIZ / "interfaz" / "dist"
LIBRES = {"/api/hola"}
SIN_FICHA = "Abre Explicador Studio desde su ícono."
SALIR_OCUPADO = "Hay un trabajo en marcha. Si sales, se detiene y se pierde lo que va de ese paso."
SALIR_INSTALANDO = "Se está instalando un componente. Si sales, se detiene; cuando vuelvas a darle a Instalar, sigue donde quedó."
SIN_PANTALLAS = ("Las pantallas no están compiladas. En la carpeta «interfaz» del programa corre "
                 "«npm ci» y luego «npm run build».")


def motores_instalados(cfg: Config) -> dict[str, bool]:
    """Qué motores hay en este equipo (sin arrancar ninguno)."""
    f = componentes.faltas(cfg)
    return {"imagen": not f["dibujos"], "voz": not f["voz"], "ffmpeg": "ffmpeg" not in f["montaje"],
            "chromium": "Chromium" not in f["montaje"]}


class Guardia:
    """Middleware ASGI (no BaseHTTPMiddleware: deja pasar intactos los eventos SSE)."""

    def __init__(self, app, ficha: str, puerto: int):
        self.app, self.ficha, self.puerto = app, ficha, puerto
        self.galleta = f"ficha_{puerto}"
        self.hosts = {f"127.0.0.1:{puerto}", f"localhost:{puerto}"}
        self.origenes = {f"http://{h}" for h in self.hosts}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cab = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        ruta = scope["path"]
        if cab.get("host", "") not in self.hosts:
            r = PlainTextResponse("Dirección no permitida.", 400)
        elif "origin" in cab and cab["origin"] not in self.origenes:
            r = PlainTextResponse("Origen no permitido.", 403)
        elif ruta == "/" and "t" in (q := parse_qs(scope.get("query_string", b"").decode("latin-1"))):
            if secrets.compare_digest(q["t"][0].encode(), self.ficha.encode()):
                r = RedirectResponse("/", 303)
                r.set_cookie(self.galleta, self.ficha, httponly=True, samesite="strict", path="/")
            else:
                r = PlainTextResponse(SIN_FICHA, 401)
        elif ruta in LIBRES or self._con_ficha(cab):
            return await self.app(scope, receive, send)
        elif ruta.startswith("/api/"):
            r = JSONResponse({"mensaje": SIN_FICHA}, 401)
        else:
            r = PlainTextResponse(SIN_FICHA, 401)
        await r(scope, receive, send)

    def _con_ficha(self, cab: dict) -> bool:
        dada = cookie_parser(cab.get("cookie", "")).get(self.galleta, "")
        return secrets.compare_digest(dada.encode(), self.ficha.encode())


class Salir(BaseModel):
    forzar: bool = False


def crear_app(cfg: Config, ficha: str, puerto: int, cola: Cola | None = None, dist: Path = DIST) -> FastAPI:
    automatico.recuperar(cfg)
    app = FastAPI(title="Explicador Studio", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg, app.state.cola, app.state.puerto = cfg, cola if cola is not None else Cola(cfg), puerto
    app.state.servidor, app.state.saliendo, app.state.inicio_claude = None, False, claude.InicioSesion()
    app.add_middleware(Guardia, ficha=ficha, puerto=puerto)

    def cerrar() -> None:
        """Cierra el programa entero: los eventos abiertos, la cola, el inicio de sesión a medias y el servidor."""
        app.state.saliendo = True
        app.state.cola.apagar()
        app.state.inicio_claude.cancelar()
        if app.state.servidor is not None:
            app.state.servidor.should_exit = True

    app.state.cerrar = cerrar

    @app.exception_handler(NoExiste)
    def no_existe(request: Request, e: NoExiste):
        return JSONResponse({"mensaje": str(e)}, 404)

    @app.get("/api/hola")
    def hola():
        return {"app": "explicador-studio", "version": VERSION}

    @app.get("/api/estado")
    def estado(request: Request):
        c = request.app.state.cola
        t = c.actual() if c is not None else None
        return {"version": VERSION, "nivel": {"dibujos": cfg.dibujos_calidad, "voz": cfg.voz_modelo}, "datos": str(cfg.datos),
                "fotos": cfg.fotos_archivo, "motores": motores_instalados(cfg), "trabajo": t.dict() if t else None}

    app.include_router(proyectos.router)
    app.include_router(guiones.router)
    app.include_router(trabajos.router)
    app.include_router(elegir.router)
    app.include_router(archivos.router)
    app.include_router(revision.router)
    app.include_router(biblioteca.router)
    app.include_router(sistema.router)
    app.include_router(claude.router)
    app.include_router(ajustes.router)
    app.include_router(componentes.router)
    app.include_router(automatico.router)
    app.include_router(desinstalar.rutas())

    @app.post("/api/salir")
    def salir(request: Request, datos: Salir | None = None):
        c = request.app.state.cola
        if c.ocupada() and not (datos and datos.forzar):
            t = c.actual()
            return JSONResponse({"mensaje": SALIR_INSTALANDO if t is not None and t.tipo == "instalar" else SALIR_OCUPADO}, 409)
        cerrar()
        return {"ok": True}

    @app.get("/")
    def pantallas():
        index = Path(dist) / "index.html"
        if not index.exists():
            return PlainTextResponse(SIN_PANTALLAS, 503)
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    app.mount("/assets", StaticFiles(directory=Path(dist) / "assets", check_dir=False), name="assets")
    return app
