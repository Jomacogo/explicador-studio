"""Revisar (dos capturas por plano) y Listo (elegir la miniatura)."""
import pytest

from app import revision
from app.proyectos import carpeta, leer
from conftest import cfg_de_prueba, cliente_de_prueba, esperar, proyecto_mini


def test_capturas_por_plano(cfg_y_cola):
    cfg, cola = cfg_y_cola; pid = proyecto_mini(cfg); esperar(cola.agregar(pid, "revisar"))
    cs = revision.capturas(cfg, pid)
    assert [(x["bloque"], x["n"]) for x in cs][:4] == [("largo", 1), ("largo", 2), ("largo", 3), ("short1", 1)]
    assert cs[0]["imagenes"] == ["trabajo/capturas/p001_1.jpg", "trabajo/capturas/p001_2.jpg"]
    assert cs[3]["t"] == "Una casa pequeña en una colina."
    assert leer(cfg, pid)["estado"]["revisar"] == "hecho"


def test_elegir_miniatura_intercambia(tmp_path):
    cfg = cfg_de_prueba(tmp_path); pid = proyecto_mini(cfg); c = carpeta(cfg, pid)
    for n, b in [("miniatura.png", b"A"), ("miniatura_v2.png", b"B"), ("miniatura_v3.png", b"C")]:
        (c / n).write_bytes(b)
    revision.elegir_miniatura(cfg, pid, "miniatura_v2.png")
    assert (c / "miniatura.png").read_bytes() == b"B" and (c / "miniatura_v2.png").read_bytes() == b"A"
    with pytest.raises(ValueError):
        revision.elegir_miniatura(cfg, pid, "guion.yaml")


def test_listo_deja_el_video_hecho(cfg_y_cola):
    cfg, cola = cfg_y_cola; pid = proyecto_mini(cfg)
    for tipo in ("dibujos", "voz", "listo"):
        assert esperar(cola.agregar(pid, tipo)).estado == "hecho"
    assert leer(cfg, pid)["estado"]["listo"] == "hecho"


def test_api_miniaturas(tmp_path):
    c = cliente_de_prueba(tmp_path); cfg = c.app.state.cfg; pid = proyecto_mini(cfg)
    for n in ("miniatura_v3.png", "miniatura.png", "miniatura_v2.png"):
        (carpeta(cfg, pid) / n).write_bytes(b"x")
    assert [m["archivo"] for m in c.get(f"/api/proyectos/{pid}/miniaturas").json()] == ["miniatura.png", "miniatura_v2.png", "miniatura_v3.png"]
    assert c.put(f"/api/proyectos/{pid}/miniatura", json={"archivo": "miniatura_v3.png"}).status_code == 200
    assert c.put(f"/api/proyectos/{pid}/miniatura", json={"archivo": "guion.yaml"}).status_code == 422
