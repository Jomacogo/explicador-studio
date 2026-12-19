"""Arma la copia que se publica, en una carpeta nueva y con historia limpia (un solo commit). No sube nada.

    python herramientas/publicar.py --destino D:/explicador-studio-publico

Sale de lo que está guardado en la rama, sin los documentos internos, y se detiene si
herramientas/revisar_secretos.py encuentra algo. El autor lleva el correo «noreply» de GitHub: el de la persona
quedaría a la vista de todos.
"""
import argparse
import io
import os
import subprocess
import sys
import tarfile
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUERA = ("docs/superpowers/", "docs/pruebas/")
AUTOR = "José M. Correa", "119750245+Jomacogo@users.noreply.github.com"
PIE = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
OCULTO = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def _git(carpeta: Path, *a: str, **env: str) -> bytes:
    return subprocess.run(["git", "-C", str(carpeta), *a], check=True, stdout=subprocess.PIPE, env={**os.environ, **env}, **OCULTO).stdout


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Arma la copia limpia que se publica")
    p.add_argument("--destino", type=Path, required=True)
    p.add_argument("--repo", type=Path, default=RAIZ)
    p.add_argument("--rama", default="main")
    a = p.parse_args(argv)
    if a.destino.exists() and any(a.destino.iterdir()):
        raise SystemExit(f"{a.destino} ya tiene cosas: usa una carpeta nueva.")
    a.destino.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(_git(a.repo, "archive", "--format=tar", a.rama))) as t:
        t.extractall(a.destino, [m for m in t if m.isfile() and not m.name.startswith(FUERA)], filter="data")
    # con el revisor de este repo: al lado tiene los patrones propios, que no se publican
    r = subprocess.run([sys.executable, "-X", "utf8", str(RAIZ / "herramientas" / "revisar_secretos.py"), str(a.destino)],
                       stdout=subprocess.PIPE, text=True, encoding="utf-8", **OCULTO)
    print(r.stdout.strip())
    if r.returncode or "Sin hallazgos." not in r.stdout:
        return 1
    version = tomllib.loads((a.destino / "pyproject.toml").read_text("utf-8"))["project"]["version"]
    nombre, correo = AUTOR
    quien = {"GIT_AUTHOR_NAME": nombre, "GIT_AUTHOR_EMAIL": correo, "GIT_COMMITTER_NAME": nombre, "GIT_COMMITTER_EMAIL": correo}
    _git(a.destino, "init", "-q", "-b", "main")
    _git(a.destino, "add", "-A")
    _git(a.destino, "commit", "-q", "-m", f"Explicador Studio {version}\n\n{PIE}", **quien)
    print(f"{a.destino}: {len(_git(a.destino, 'ls-files').splitlines())} archivos en un commit. No se subió nada.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
