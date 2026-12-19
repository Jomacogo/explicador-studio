import json
import shutil

import pytest
import yaml

from conftest import DATOS
from motor.guion import Mal, armar, resumen

TEMA = json.loads((DATOS / "tema_mini.json").read_text("utf-8"))


def _copia(tmp_path, cambio=None):
    shutil.copytree(DATOS / "guion_mini", tmp_path / "v")
    if cambio:
        f = tmp_path / "v" / "guion.yaml"
        y = yaml.safe_load(f.read_text("utf-8")); y["largo"][0].update(cambio)
        f.write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    return tmp_path / "v"


def test_armar_devuelve_guion_y_avisos(tmp_path):
    g, avisos = armar(_copia(tmp_path), TEMA)
    assert len(g["escenas"]) == 3 and len(g["shorts"][0]["escenas"]) == 2
    assert g["formas"] == {"casa": ["h", "v"]}
    assert (tmp_path / "v" / "guion.json").exists()
    assert any("misterio" in a for a in avisos)


def test_avisos_sin_referencias_internas(tmp_path):
    _, avisos = armar(_copia(tmp_path), TEMA)
    texto = " ".join(avisos)
    for interno in ("LEEME", "José", "análisis", "-dic", "julio"):
        assert interno not in texto


def test_resumen_cuenta_planos(tmp_path):
    g, _ = armar(_copia(tmp_path), TEMA)
    r = resumen(g)
    assert r[0].startswith("largo: 3 planos") and r[1].startswith("short 1: 2 planos")


@pytest.mark.parametrize("cambio,mensaje", [
    ({"t": "Tenía 3 casas."}, "con letras"),
    ({"im": "barco"}, "«barco» no está en «dibujos»"),
    ({"titulo": "X @una vaca"}, "«@una vaca» no se dice"),
    ({"plano": "pelicula"}, "desconocida"),
])
def test_errores_nombran_el_plano(tmp_path, cambio, mensaje):
    with pytest.raises(Mal) as e:
        armar(_copia(tmp_path, cambio), TEMA)
    assert "largo plano 1" in str(e.value) and mensaje in str(e.value)


def test_mal_no_cierra_el_programa():
    assert issubclass(Mal, Exception) and not issubclass(Mal, SystemExit)


def _sin(tmp_path, *ruta):
    c = _copia(tmp_path)
    f = c / "guion.yaml"
    y = yaml.safe_load(f.read_text("utf-8"))
    nodo = y
    for k in ruta[:-1]:
        nodo = nodo[k]
    del nodo[ruta[-1]]
    f.write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    return c


@pytest.mark.parametrize("ruta,mensaje", [
    (("titulo",), "falta «titulo»"),
    (("descripcion",), "falta «descripcion»"),
    (("miniatura",), "falta «miniatura»"),
    (("miniatura", "fondo"), "miniatura: falta «fondo»"),
    (("miniatura", "texto"), "miniatura: falta «texto»"),
    (("shorts", 0, "titulo"), "short 1: falta «titulo»"),
])
def test_faltan_datos_de_publicacion(tmp_path, ruta, mensaje):
    with pytest.raises(Mal, match=mensaje):
        armar(_sin(tmp_path, *ruta), TEMA)


def test_miniatura_de_palabra_no_pide_texto(tmp_path):
    c = _copia(tmp_path)
    f = c / "guion.yaml"
    y = yaml.safe_load(f.read_text("utf-8"))
    y["miniatura"] = {"etiqueta": "UNA", "palabra": "CASA", "prompt": "a house, gold line art on pure black"}
    del y["etiquetas"]
    f.write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    g, _ = armar(c, TEMA)
    assert g["etiquetas"] == []


# --- fotos de archivo apagadas y tope de dibujos ---------------------------------------------------------------------

FOTO = {"plano": "archivo", "archivo": "File:Casa.jpg"}


def _con(tmp_path, largo=None, short=None, dibujos=0):
    """guion_mini con una foto en el plano `largo` y/o `short` (desde 1), y `dibujos` dibujos en total, todos usados."""
    c = _copia(tmp_path)
    f = c / "guion.yaml"
    y = yaml.safe_load(f.read_text("utf-8"))
    for planos, n in ((y["largo"], largo), (y["shorts"][0]["planos"], short)):
        if n:
            planos[n - 1] = {"t": planos[n - 1]["t"], **FOTO}
    for k in range(1, dibujos):
        y["dibujos"][f"d{k}"] = {"p": "a small door"}
        y["largo"].append({"t": "Otra puerta más.", "im": f"d{k}"})
    f.write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    return c


def test_aviso_por_foto_con_fotos_apagadas(tmp_path):
    _, avisos = armar(_con(tmp_path, largo=3, short=2), TEMA, fotos=False)
    assert "plano 3: es una foto de archivo y las fotos están apagadas en Ajustes" in avisos
    assert "short 1, plano 2: es una foto de archivo y las fotos están apagadas en Ajustes" in avisos


def test_con_las_fotos_encendidas_no_avisa(tmp_path):
    _, avisos = armar(_con(tmp_path, largo=3), TEMA)
    assert not any("apagadas" in a for a in avisos)


def test_aviso_por_pasarse_del_tope(tmp_path):
    c = _con(tmp_path, dibujos=17)
    _, avisos = armar(c, TEMA, tope_dibujos=15)
    assert "hay 17 dibujos y con la calidad Liviana el tope es 15: arma los demás planos con mapas o plantillas" in avisos
    assert not any("el tope es" in a for a in armar(c, TEMA, tope_dibujos=17)[1] + armar(c, TEMA)[1])


# --- solo un short ------------------------------------------------------------------------------------------------------

def _short(tmp_path, **cambios):
    c = tmp_path / "corto"
    shutil.copytree(DATOS / "guion_short", c)
    if cambios:
        y = yaml.safe_load((c / "guion.yaml").read_text("utf-8"))
        y["shorts"][0].update(cambios)
        (c / "guion.yaml").write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    return c


def test_armar_solo_short(tmp_path):
    g, avisos = armar(_short(tmp_path), TEMA, solo_short=True)
    assert g["escenas"] == [] and len(g["shorts"]) == 1 and g["titulo"] == g["shorts"][0]["titulo"]
    assert avisos == []   # no se revisa como largo ni se le pide miniatura
    assert g["formas"]["casa"] == ["v"]   # nada se dibuja a lo ancho
    assert [l.split(":")[0] for l in resumen(g)] == ["short 1", "dibujos"]


@pytest.mark.parametrize("cambio", ["largo", "dos", "ninguno"])
def test_short_solo_con_largo_es_un_error(tmp_path, cambio):
    c = _short(tmp_path)
    y = yaml.safe_load((c / "guion.yaml").read_text("utf-8"))
    if cambio == "largo":
        y["largo"] = y["shorts"][0]["planos"][:3]
    else:
        y["shorts"] = y["shorts"] * 2 if cambio == "dos" else []
    (c / "guion.yaml").write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    with pytest.raises(Mal, match="^Este video es solo un short: el guion lleva un solo short y no lleva «largo».$"):
        armar(c, TEMA, solo_short=True)


@pytest.mark.parametrize("cambios", [{"descripcion": "¿Y tú? Míralo: {LARGO}"}, {"refiere_largo": True}])
def test_short_solo_no_invita_al_largo(tmp_path, cambios):
    _, avisos = armar(_short(tmp_path, **cambios), TEMA, solo_short=True)
    assert avisos == ["short 1: es solo un short; no puede invitar a ver un largo"]


def test_short_solo_sin_titulo_lo_dice(tmp_path):
    with pytest.raises(Mal, match="short 1: falta «titulo»"):
        armar(_short(tmp_path, titulo=""), TEMA, solo_short=True)


def test_short_despues_no_pide_misma_hora(tmp_path):
    """Un short que se saca cuando el largo ya está publicado no puede salir a su misma hora."""
    from motor.guion import revisar_short
    c = tmp_path / "auto"
    shutil.copytree(DATOS / "guion_auto", c)
    g, _ = armar(c, TEMA)
    g["publicar_en"] = "2026-12-18T17:00"
    s = {**g["shorts"][0], "descripcion": "¿Y tú? {LARGO}"}
    assert any("misma hora" in a for a in revisar_short(2, s, g))
    assert not any("misma hora" in a for a in revisar_short(2, {**s, "despues": True}, g))
    assert any("falta {LARGO}" in a for a in revisar_short(2, {**s, "despues": True, "descripcion": "¿?", "refiere_largo": True}, g))
