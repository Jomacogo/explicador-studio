"""Explicador Studio: la ventana del motor (servidor local y pantallas)."""
from importlib.metadata import PackageNotFoundError, version

try:
    VERSION = version("explicador-studio")
except PackageNotFoundError:  # corriendo desde una copia sin instalar
    VERSION = "0.0.0"
