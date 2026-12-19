"""Instalador de mentira: imita la salida de `python -m motores.instalar` sin bajar nada.

INSTALADOR_FALSO (archivo JSON, opcional): {"espera": segundos por línea, "falla": {"voz": "mensaje"},
"guarda": {campos de «motores» para ajustes.json}, "deja": {"voz": [rutas que crea, relativas al programa]}}.
Anota sus argumentos en <programa>/instalador_falso.jsonl.
"""
import json
import os
import sys
import time
from pathlib import Path

NOMBRES = {"dibujos": "Motor de dibujo", "voz": "Motor de voz", "montaje": "Montaje", "claude": "Claude Code"}


def main():
    que = sys.argv[1]
    programa, datos = Path(os.environ["EXPLICADOR_PROGRAMA"]), Path(os.environ["EXPLICADOR_DATOS"])
    conf = os.environ.get("INSTALADOR_FALSO")
    conf = json.loads(Path(conf).read_text("utf-8")) if conf else {}
    programa.mkdir(parents=True, exist_ok=True)
    with open(programa / "instalador_falso.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(sys.argv[1:]) + "\n")
    for k in (0, 50, 100):
        print(f"descarga {k}/100 MB {que}", flush=True)
        time.sleep(conf.get("espera", 0.02))
    if msg := conf.get("falla", {}).get(que):
        print(msg, flush=True)
        return 1
    for r in conf.get("deja", {}).get(que, []):
        (programa / r).parent.mkdir(parents=True, exist_ok=True)
        (programa / r).write_text("")
    if conf.get("guarda"):
        a = datos / "ajustes.json"
        d = json.loads(a.read_text("utf-8")) if a.exists() else {}
        d.setdefault("motores", {}).update(conf["guarda"])
        a.parent.mkdir(parents=True, exist_ok=True)
        a.write_text(json.dumps(d), "utf-8")
    print(f"{NOMBRES[que]} listo.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
