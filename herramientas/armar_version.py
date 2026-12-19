"""Arma el zip de una versión, el que baja instalar.ps1.

    python herramientas/armar_version.py --salida dist/explicador-studio.zip

Lleva lo que está en git (no lo que esté a medio hacer en la carpeta) más la interfaz compilada, todo bajo
`explicador-studio/`. No lleva las pruebas, las herramientas ni los documentos de trabajo.
"""
import argparse
import io
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PREFIJO = "explicador-studio/"
FUERA = ("docs/superpowers/", "docs/pruebas/", "pruebas/", "herramientas/", ".github/", "interfaz/")   # de interfaz/, solo dist
OCULTO = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def _git(*a: str) -> bytes:
    return subprocess.run(["git", *a], cwd=RAIZ, check=True, stdout=subprocess.PIPE, **OCULTO).stdout


def compilar() -> None:
    npm = ["cmd", "/c", "npm"] if sys.platform == "win32" else ["npm"]   # npm es un .cmd; va sin ventana
    for orden in ("ci", "run build"):
        subprocess.run([*npm, *orden.split()], cwd=RAIZ / "interfaz", check=True, **OCULTO)


def armar(salida: Path, dist: Path) -> int:
    """Escribe el zip y devuelve cuántos archivos lleva."""
    if not (dist / "index.html").is_file():
        raise SystemExit(f"Falta la interfaz compilada en {dist}: corre «npm run build» en interfaz/.")
    arbol = _git("write-tree").decode().strip()   # lo que hay en el índice de git
    salida.parent.mkdir(parents=True, exist_ok=True)
    parcial = salida.with_name(salida.name + ".parcial")
    n = 0
    with zipfile.ZipFile(parcial, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        with tarfile.open(fileobj=io.BytesIO(_git("archive", "--format=tar", arbol))) as t:
            for m in t:
                if m.isfile() and not m.name.startswith(FUERA):
                    z.writestr(PREFIJO + m.name, t.extractfile(m).read())
                    n += 1
        for f in sorted(dist.rglob("*")):
            if f.is_file():
                z.write(f, PREFIJO + "interfaz/dist/" + f.relative_to(dist).as_posix())
                n += 1
    parcial.replace(salida)
    return n


def main() -> None:
    p = argparse.ArgumentParser(description="Arma el zip de una versión")
    p.add_argument("--salida", type=Path, required=True)
    p.add_argument("--dist", type=Path, default=RAIZ / "interfaz" / "dist")
    p.add_argument("--sin-compilar", action="store_true", help="usa la interfaz que ya está en --dist")
    a = p.parse_args()
    if not a.sin_compilar:
        compilar()
    n = armar(a.salida, a.dist)
    print(f"{a.salida}: {n} archivos, {a.salida.stat().st_size / 2**20:.1f} MB")


if __name__ == "__main__":
    main()
