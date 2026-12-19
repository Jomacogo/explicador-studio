"""Línea de comandos del motor (la usa la app y también se puede usar a mano).

    python -m motor armar <carpeta> --estilo <nombre o carpeta>
    python -m motor <paso> <carpeta> --estilo <nombre o carpeta> [semillas o planos]

Pasos: dibujos [semillas…] [--solo n1,n2] · revisar [planos «1,4,7»] · voz · largo · shorts · miniatura · paquetes · preparar · todo
Antes de cada paso se vuelve a armar guion.json desde guion.yaml, así nunca se monta un guion viejo.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from motores import perfiles

from . import archivo, config, estilo, guion
from .explicador import PASOS, ejecutar


def _armar(carpeta: Path, estilo_dir: Path, cfg: config.Config) -> dict:
    tema = estilo.leer_tema(estilo_dir)
    if not (carpeta / "guion.yaml").exists():
        return json.loads((carpeta / "guion.json").read_text(encoding="utf-8"))
    g, avisos = guion.armar(carpeta, tema, **perfiles.limites(cfg), solo_short=guion.es_solo_short(carpeta))
    for linea in guion.resumen(g):
        print(linea)
    for a in avisos:
        print("aviso:", a, file=sys.stderr)
    return g


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m motor", description=__doc__.split("\n")[0])
    ap.add_argument("paso", choices=("armar", *PASOS))
    ap.add_argument("carpeta", type=Path)
    ap.add_argument("argumentos", nargs="*")
    ap.add_argument("--estilo", required=True)
    ap.add_argument("--solo", default="", help="dibujos: solo estos nombres, separados por comas (p. ej. casa,casa__v)")
    a = ap.parse_args(argv)
    carpeta = a.carpeta.resolve()
    try:
        cfg = config.cargar()
        estilo_dir = estilo.buscar(a.estilo, cfg)
        g = _armar(carpeta, estilo_dir, cfg)
        if a.paso != "armar":
            ejecutar(estilo_dir, g, carpeta, a.paso, cfg, tuple(a.argumentos), solo=tuple(x for x in a.solo.split(",") if x))
    except (guion.Mal, archivo.FotosApagadas, FileNotFoundError) as e:
        print(e, file=sys.stderr, flush=True)
        return 2
    except RuntimeError as e:
        print(e, file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
