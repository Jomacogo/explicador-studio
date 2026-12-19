"""Imita la línea de comandos del motor (`python -m motor <paso> <carpeta> … --estilo X`) sin GPU.

Escribe los mismos archivos con los mismos nombres (imágenes de un color, mp4 de mentira) e imprime
las mismas líneas de avance. Para las pruebas:
- `<carpeta>/falla_<paso>`: imprime su texto (o «El motor de voz terminó con código 1» si está vacío) y sale con 1.
- MOTOR_FALSO_PAUSA=<s>: espera tras cada línea (trabajos lentos).
- MOTOR_FALSO_LATIDO=<ruta>: escribe la hora en <ruta> cada 0,1 s y abre un hijo que hace lo mismo
  en <ruta>.hijo (como el ComfyUI que abre el motor de verdad).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from PIL import Image

from motor import config, estilo, guion
from motor import dibujos as mdib
from motor.paquetes import limpio

PAUSA = float(os.environ.get("MOTOR_FALSO_PAUSA") or 0)
HIJO = ("import pathlib, sys, time\np = pathlib.Path(sys.argv[1])\nwhile True:\n"
        "    try:\n        p.write_text(str(time.time()))\n    except OSError:\n        pass\n    time.sleep(0.1)\n")


def decir(s: str, error: bool = False) -> None:
    print(s, file=sys.stderr if error else sys.stdout, flush=True)
    if PAUSA:
        time.sleep(PAUSA)


def _color(clave: str) -> tuple[int, int, int]:
    h = hashlib.sha1(clave.encode()).digest()
    return h[0], h[1], h[2]


def _imagen(ruta: Path, w: int, h: int, clave: str, formato: str = "PNG") -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (w, h), _color(clave)).save(ruta, formato)


def _latir(ruta: str) -> None:
    p = Path(ruta)
    while True:
        try:
            p.write_text(str(time.time()))
        except OSError:
            pass
        time.sleep(0.1)


def _partes(c: Path, g: dict):
    return ([("largo", c / "trabajo", g["escenas"])] if g["escenas"] else []) + [
        (f"short{k}", c / "trabajo" / f"short{k}", s["escenas"]) for k, s in enumerate(g.get("shorts", []), 1)]


def dibujos(c, g, tema, estilo_dir, semillas, solo):
    f = c / "elegidos.json"
    elegidos = json.loads(f.read_text("utf-8")) if f.exists() else {}
    formas = {k: set(v) for k, v in g["formas"].items()}
    trab = mdib._trabajos(tema, g["dibujos"], formas, c / "trabajo" / "dibujos", semillas, estilo_dir / "estilo",
                          elegidos, solo or None)
    pend = [t for t in trab if not t[3].exists()]
    for k, (_, _, _, dst, w, h, s) in enumerate(pend):
        _imagen(dst, w, h, dst.stem)
        decir(f"  imagen {k + 1}/{len(pend)} {dst.stem}")


def miniatura(c, g):
    for k, n in enumerate(["miniatura.png", "miniatura_v2.png", "miniatura_v3.png"]):
        _imagen(c / n, 1280, 720, f"{c.name}-{n}-{time.time()}")
        decir(f"  miniatura {k + 1}/3")


def voz(c, g):
    partes = _partes(c, g)
    total = sum(len(es) for _, _, es in partes)
    decir(f"{time.strftime('%H:%M:%S')} modelos listos en 1s; {total} clips")
    hechos, lote = 0, 0
    while hechos < total:
        n = min(3, total - hechos)
        hechos += n; lote += 1
        decir(f"{time.strftime('%H:%M:%S')} intento 1 lote {lote}: {n} clips, 9s de audio en 9s · {hechos}/{total} listos")
    for _, w, es in partes:
        (w / "voz").mkdir(parents=True, exist_ok=True)
        tl = [{"i": i, "t": e["t"], "s": 2.0 * i, "e": 2.0 * i + 2.0, "palabras": []} for i, e in enumerate(es)]
        (w / "voz" / "timeline.json").write_text(json.dumps(tl, ensure_ascii=False), "utf-8")


def revisar(c, g):
    for _, w, es in _partes(c, g):
        cap = w / "capturas"
        shutil.rmtree(cap, ignore_errors=True)
        for i in range(len(es)):
            for k in (1, 2):
                _imagen(cap / f"p{i + 1:03d}_{k}.jpg", 480, 270, f"{w.name}{i}{k}", "JPEG")
        decir(f"  capturas {w.name}: {len(es)} planos")


def _montar(dst: Path, w: Path, es: list, n: int = 4):
    huella, marca = hashlib.sha1(json.dumps(es, ensure_ascii=False, default=str).encode()).hexdigest(), w / "hecho.sha1"
    if dst.exists() and marca.exists() and marca.read_text() == huella:
        os.utime(dst)
        decir(f"  {dst.name}: ya estaba hecho")
        return
    for k in range(n + 1):
        decir(f"  montaje {k}/{n}")
    dst.write_bytes(b"mp4 falso")
    w.mkdir(parents=True, exist_ok=True)
    marca.write_text(huella)
    decir(f"  listo {dst.name}")


def largo(c, g):
    _montar(c / (limpio(g["titulo"]) + ".mp4"), c / "trabajo", g["escenas"])


def shorts(c, g):
    for k, s in enumerate(g.get("shorts", []), 1):
        _montar(c / f"short{k}.mp4", c / "trabajo" / f"short{k}", s["escenas"])


def paquetes(c, g):
    lv = limpio(g["titulo"]) + ".mp4"
    if g["escenas"]:
        if not (c / lv).exists():
            decir(f"falta el largo: {c / lv}", error=True)
            sys.exit(1)
        (c / "paquete_largo.json").write_text(json.dumps(
            {"archivo": lv, "titulo": g["titulo"], "descripcion": g["descripcion"], "etiquetas": g.get("etiquetas", []),
             "miniatura": "miniatura.png", "categoria": "27"}, ensure_ascii=False, indent=1), "utf-8")
    for k, s in enumerate(g.get("shorts", []), 1):
        (c / f"paquete_short{k}.json").write_text(json.dumps(
            {"archivo": f"short{k}.mp4", "titulo": s.get("titulo", g["titulo"]), "descripcion": s.get("descripcion", ""),
             "etiquetas": g.get("etiquetas", [])}, ensure_ascii=False, indent=1), "utf-8")
    decir("paquetes listos:")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("paso")
    ap.add_argument("carpeta", type=Path)
    ap.add_argument("argumentos", nargs="*")
    ap.add_argument("--estilo", required=True)
    ap.add_argument("--solo", default="")
    a = ap.parse_args(argv)
    c = a.carpeta.resolve()
    if lat := os.environ.get("MOTOR_FALSO_LATIDO"):
        threading.Thread(target=_latir, args=(lat,), daemon=True).start()
        extra = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
        subprocess.Popen([sys.executable, "-c", HIJO, lat + ".hijo"], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **extra)
    if (falla := c / f"falla_{a.paso}").exists():
        decir(falla.read_text("utf-8").strip() or "El motor de voz terminó con código 1", error=True)
        return 1
    estilo_dir = estilo.buscar(a.estilo, config.cargar())
    tema = estilo.leer_tema(estilo_dir)
    try:
        g, _ = guion.armar(c, tema, solo_short=guion.es_solo_short(c))
    except guion.Mal as e:
        decir(str(e), error=True)
        return 2
    for linea in guion.resumen(g):
        decir(linea)
    solo = {x for x in a.solo.split(",") if x}
    if a.paso == "dibujos":
        dibujos(c, g, tema, estilo_dir, tuple(int(x) for x in a.argumentos) or (11, 12), solo)
    elif a.paso == "todo":
        dibujos(c, g, tema, estilo_dir, (11,), set())
        for paso in (miniatura, voz, largo, shorts, paquetes):
            if g["escenas"] or paso not in (miniatura, largo):
                paso(c, g)
    else:
        {"miniatura": miniatura, "voz": voz, "revisar": revisar, "largo": largo, "shorts": shorts,
         "paquetes": paquetes}[a.paso](c, g)
    if lat:
        while True:  # como un ComfyUI que no se cierra: solo lo para cancelar
            time.sleep(0.1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
