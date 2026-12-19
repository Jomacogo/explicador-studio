"""Monta un video con las plantillas SVG de index.html en Chromium (Playwright) y ffmpeg.

    python -m motor.montaje.render datos <montaje.json> <salida.json>                -> tiempos y efectos de cada plano
    python -m motor.montaje.render hoja  <montaje.json> <carpeta> [n,n…]             -> dos capturas por plano, para revisar
    python -m motor.montaje.render video <montaje.json> <salida.mp4> <desde> <hasta> -> fotogramas [desde, hasta) sin sonido
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path

FPS = 30
AQUI = Path(__file__).resolve().parent


class FaltaComponente(RuntimeError):
    """Falta algo del equipo (Chromium, ffmpeg) y el mensaje dice cómo resolverlo."""


def usar_navegador_propio() -> None:
    """El Chromium que instaló el programa (motores/montaje.py), si no se dijo otro."""
    from motor.config import carpeta_programa
    propio = carpeta_programa() / "navegador"
    if propio.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(propio))


@contextmanager
def _pagina(montaje: Path):
    from playwright.sync_api import Error, sync_playwright
    usar_navegador_propio()
    m = json.loads(Path(montaje).read_text(encoding="utf-8"))
    with sync_playwright() as pw:
        try:
            nav = pw.chromium.launch(args=["--allow-file-access-from-files", "--force-color-profile=srgb"])
        except Error as e:
            if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
                raise FaltaComponente("Falta instalar las herramientas del montaje. Ve a Componentes.") from e
            raise
        try:
            pag = nav.new_page(viewport={"width": m["W"], "height": m["H"]})
            pag.on("pageerror", lambda e: print("ERROR en la página:", e, file=sys.stderr, flush=True))
            pag.goto((AQUI / "index.html").as_uri())
            try:
                tl = pag.evaluate("m => preparar(m)", m)
            except Error as e:
                raise RuntimeError(str(e).split("\n")[0].removeprefix("Error: ")) from None
            yield pag, tl
        finally:
            nav.close()


def datos(montaje: Path, salida: Path) -> None:
    with _pagina(montaje) as (_, tl):
        Path(salida).write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")


def hoja(montaje: Path, carpeta: Path, solo: set[int] | None = None) -> None:
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    with _pagina(montaje) as (pag, tl):
        for i, p in enumerate(tl):
            if solo and i + 1 not in solo:
                continue
            pag.evaluate("([a, b]) => cargar(a, b)", [p["s"], p["e"]])
            for k, f in ((1, 0.45), (2, 0.97)):
                pag.evaluate("t => seek(t)", p["s"] + (p["e"] - p["s"]) * f)
                pag.screenshot(path=str(carpeta / f"p{i + 1:03d}_{k}.jpg"), type="jpeg", quality=85)


def video(montaje: Path, salida: Path, desde: int, hasta: int, ffmpeg: str = "ffmpeg") -> None:
    exe = shutil.which(ffmpeg)
    if not exe:
        raise FaltaComponente(f"Falta ffmpeg («{ffmpeg}» no está instalado o no está en el PATH)")
    with _pagina(montaje) as (pag, _):
        pag.evaluate("([a, b]) => cargar(a, b)", [desde / FPS - 0.1, hasta / FPS + 0.1])
        ff = subprocess.Popen([exe, "-loglevel", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-r", str(FPS), "-i", "-",
                               "-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS),
                               str(salida)], stdin=subprocess.PIPE)
        try:
            for i in range(desde, hasta):
                pag.evaluate("t => seek(t)", i / FPS)
                img = pag.screenshot(type="jpeg", quality=95)
                if ff.poll() is not None:
                    raise RuntimeError(f"ffmpeg se cerró con código {ff.returncode}")
                ff.stdin.write(img)
                if (i - desde) % 600 == 0:
                    print(f"  montaje {i - desde}/{hasta - desde}", flush=True)
            ff.stdin.close()
            if ff.wait():
                raise RuntimeError(f"ffmpeg terminó con código {ff.returncode}")
        finally:
            if ff.poll() is None:
                ff.kill()


def main(argv: list[str]) -> int:
    try:
        modo, m, salida = argv[0], Path(argv[1]), Path(argv[2])
        if modo == "datos":
            datos(m, salida)
        elif modo == "hoja":
            hoja(m, salida, {int(x) for x in argv[3].split(",")} if len(argv) > 3 and argv[3] else None)
        elif modo == "video":
            video(m, salida, int(argv[3]), int(argv[4]), *(argv[5:6]))
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except (RuntimeError, OSError) as e:
        print(e, file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
