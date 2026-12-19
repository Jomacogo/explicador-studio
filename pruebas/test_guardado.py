"""Guardar sin estropear nada si se va la luz, y guiones con planos raros sin errores internos."""
import os

import pytest

from app import automatico, encargos, proyectos


def _se_va_la_luz(monkeypatch):
    def falla(*a, **k):
        raise OSError("se fue la luz")
    monkeypatch.setattr(os, "replace", falla)


def test_un_corte_al_guardar_no_estropea_proyecto_json(cfg_y_cola, monkeypatch):
    cfg, _ = cfg_y_cola
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra")
    f = proyectos.carpeta(cfg, pid) / "proyecto.json"
    antes = f.read_text("utf-8")
    _se_va_la_luz(monkeypatch)
    with pytest.raises(OSError):
        proyectos.guardar(cfg, pid, tema="Otra")
    monkeypatch.undo()
    assert f.read_text("utf-8") == antes and not list(f.parent.glob("*.tmp"))


def test_un_corte_al_anotar_no_borra_lo_que_hizo_claude(cfg_y_cola, monkeypatch):
    cfg, _ = cfg_y_cola
    c = proyectos.carpeta(cfg, proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra"))
    automatico.anotar(c, "tema", "Elegí el tema.")
    _se_va_la_luz(monkeypatch)
    with pytest.raises(OSError):
        automatico.anotar(c, "guion", "Escribí el guion.")
    monkeypatch.undo()
    assert [h["texto"] for h in automatico.hecho(c)] == ["Elegí el tema."]


def test_plano_suelto_en_el_guion_no_es_un_error_interno():
    g = {"escenas": ["un texto suelto"], "shorts": [{"escenas": [None]}]}
    fijos = [{"bloque": "largo", "n": 1, "t": "Mi frase"}]
    assert encargos.textos_fijos_perdidos(g, fijos) == fijos


def test_cambio_con_plano_suelto_no_es_un_error_interno(cfg_y_cola):
    cfg, _ = cfg_y_cola
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra")
    c = proyectos.carpeta(cfg, pid)
    (c / "guion.yaml").write_text("titulo: x\nlargo:\n  - un texto suelto\n  - {t: Mi frase}\n", "utf-8")
    fijo = {"bloque": "largo", "n": 2, "t": "Mi frase"}
    proyectos.actualizar(cfg, pid, lambda p: p.update(a_mano={"dibujos": [], "planos": [fijo], "miniatura": False}))
    automatico._fijos_tras_cambio(cfg, pid, c)
    assert proyectos.a_mano(proyectos.leer(cfg, pid))["planos"] == [fijo]
