import numpy as np
import soundfile

from motor.mapa import trazos
from motor.musica import generar
from motor.narrador import POSES
from motor.sonido import SONIDOS


def test_sonidos_y_musica(tmp_path):
    for nombre, f in SONIDOS.items():
        x = f()
        assert x.ndim == 1 and len(x) > 0 and np.isfinite(x).all(), nombre
    generar(tmp_path / "m.wav", 3.0, semilla=5)
    assert abs(soundfile.info(str(tmp_path / "m.wav")).duration - 3.0) < 0.1


def test_poses_del_presentador():
    assert set(POSES) == {"piensa", "senala", "duda", "explica", "alerta", "sorpresa"}


def test_mapa_de_colombia_tiene_tierra():
    t = trazos({"centro": [-74, 4], "ancho": 20}, 1920, 1080)
    assert isinstance(t, dict) and any(t.values())
