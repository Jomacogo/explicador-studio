"""Avance de un trabajo, leído línea a línea de la salida del motor."""
from __future__ import annotations

import re

_FASES = [(re.compile(r"^\s*imagen (\d+)/(\d+)\b"), "dibujos"),
          (re.compile(r"^\s*miniatura (\d+)/(\d+)\b"), "miniatura"),
          (re.compile(r"^\s*montaje (\d+)/(\d+)\b"), "montaje"),
          (re.compile(r"^\s*descarga (\d+)/(\d+) MB\b"), "descarga")]
_VOZ = re.compile(r"modelos listos en [^;]*; (\d+) clips")
_LOTE = re.compile(r"intento (\d+) lote \d+: (\d+) clips")


class Progreso:
    def __init__(self):
        self.fase: str | None = None
        self.hecho = 0
        self.total = 0

    def linea(self, s: str) -> bool:
        """Lee una línea; True si cambió el avance."""
        antes = self.dict()
        for rx, fase in _FASES:
            if m := rx.search(s):
                self.fase, self.hecho, self.total = fase, int(m[1]), int(m[2])
                break
        else:
            if m := _VOZ.search(s):
                self.fase, self.hecho, self.total = "voz", 0, int(m[1])
            elif (m := _LOTE.search(s)) and self.fase == "voz" and m[1] == "1":  # los reintentos no suman
                self.hecho = min(self.total, self.hecho + int(m[2]))
        return self.dict() != antes

    def dict(self) -> dict | None:
        return {"fase": self.fase, "hecho": self.hecho, "total": self.total} if self.fase else None
