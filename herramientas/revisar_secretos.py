"""Busca secretos y datos personales antes de publicar el repositorio.

Uso: python herramientas/revisar_secretos.py [carpeta]
Sale con código 1 si encuentra algo. Los patrones propios de quien publica (usuario de Windows, correo,
canales) van en herramientas/patrones_locales.txt, uno por línea; ese archivo nunca se publica.
"""
from __future__ import annotations

import fnmatch
import sys
from pathlib import Path

NOMBRES = ["client_secret*", "token*.json", ".env", "*.pem"]
GENERICOS = ["refresh_token", "client_secret", "PRIVATE KEY-----"]
SALTAR_CARPETAS = {".venv", ".git", "node_modules", "__pycache__", ".pytest_cache", ".superpowers"}
SALTAR_RUTAS = ["docs/superpowers", "docs/pruebas"]
SALTAR_ARCHIVOS = {"revisar_secretos.py", "test_revisar_secretos.py", "patrones_locales.txt", ".gitignore"}
MAX_BYTES = 20 * 1024 * 1024


def _saltar(rel: str) -> bool:
    partes = rel.split("/")
    return (any(p in SALTAR_CARPETAS for p in partes[:-1]) or partes[-1] in SALTAR_ARCHIVOS
            or any(rel == r or rel.startswith(r + "/") for r in SALTAR_RUTAS))


def _texto(f: Path) -> str | None:
    if f.stat().st_size > MAX_BYTES:
        return None
    b = f.read_bytes()
    if b"\x00" in b[:8192]:
        return None
    return b.decode("utf-8", errors="ignore").lower()


def buscar(raiz: Path, patrones: list[str]) -> list[str]:
    raiz = Path(raiz)
    pats = [p.lower() for p in patrones if p.strip()]
    hallados = []
    for f in sorted(raiz.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(raiz).as_posix()
        if _saltar(rel):
            continue
        if any(fnmatch.fnmatch(f.name, n) for n in NOMBRES):
            hallados.append(rel)
            continue
        t = _texto(f)
        if t and any(p in t for p in pats):
            hallados.append(rel)
    return hallados


def main(argv: list[str]) -> int:
    raiz = Path(argv[0]) if argv else Path(__file__).resolve().parent.parent
    patrones = list(GENERICOS)
    locales = Path(__file__).with_name("patrones_locales.txt")
    if locales.exists():
        patrones += [l.strip() for l in locales.read_text("utf-8").splitlines() if l.strip()]
    hallados = buscar(raiz, patrones)
    print("Aviso: docs/superpowers y docs/pruebas (documentos internos) no se revisan: no se publican.")
    for h in hallados:
        print("PROBLEMA:", h)
    print("Sin hallazgos." if not hallados else f"{len(hallados)} archivo(s) con problemas.")
    return 1 if hallados else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
