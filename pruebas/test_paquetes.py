import json

import numpy as np

from motor.archivo import en_cache, guardar_imagen, leer_imagen
from motor.paquetes import limpio, paquetes


def test_paquetes_capitulos_y_creditos(tmp_path):
    g = {"titulo": 'Título: "raro"?', "descripcion": "Intro\n{CAPITULOS}", "etiquetas": ["a"],
         "escenas": [{"t": "a", "cap": "Inicio"}, {"t": "b"}, {"t": "c", "cap": "Final"}],
         "shorts": [{"titulo": "S", "descripcion": "D", "escenas": [{"t": "x"}]}]}
    tl = [{"s": 0}, {"s": 30}, {"s": 75.4}]
    (tmp_path / "L.mp4").write_bytes(b"")
    hechos = paquetes(g, tmp_path, tmp_path / "L.mp4", tl, tmp_path / "cache")
    pk = json.loads((tmp_path / "paquete_largo.json").read_text("utf-8"))
    assert "00:00 Inicio\n01:15 Final" in pk["descripcion"] and pk["archivo"] == "L.mp4"
    assert json.loads((tmp_path / "paquete_short1.json").read_text("utf-8"))["archivo"] == "short1.mp4"
    assert [p.name for p in hechos] == ["paquete_largo.json", "paquete_short1.json"]
    assert limpio('Título: "raro"?') == "Título raro"


def test_marcadores_de_subida_quedan_intactos(tmp_path):
    g = {"titulo": "T", "descripcion": "Mira {URL:2026-12-01_roma}", "etiquetas": [], "escenas": [{"t": "a"}],
         "shorts": [{"titulo": "S", "descripcion": "Largo: {LARGO}", "escenas": [{"t": "x"}]}]}
    paquetes(g, tmp_path, tmp_path / "L.mp4", [{"s": 0}], tmp_path / "cache")
    assert "{URL:2026-12-01_roma}" in json.loads((tmp_path / "paquete_largo.json").read_text("utf-8"))["descripcion"]
    assert "{LARGO}" in json.loads((tmp_path / "paquete_short1.json").read_text("utf-8"))["descripcion"]


def test_cache_de_archivo_en_la_carpeta_dada(tmp_path):
    c = en_cache("File:Água ñandú.jpg", tmp_path / "cache")
    assert c.parent == tmp_path / "cache" and c.suffix == ".jpg" and c.name.isascii()
    assert en_cache("File:Água ñandú.jpg", tmp_path / "cache") == c


def test_imagenes_con_tildes(tmp_path):
    ruta = tmp_path / "Mis vídeos ñ" / "a.jpg"; ruta.parent.mkdir()
    guardar_imagen(ruta, np.full((10, 12, 3), 200, np.uint8))
    assert leer_imagen(ruta).shape == (10, 12, 3)
