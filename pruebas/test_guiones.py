"""Guion: pegar, revisar (con el plano que falla) y cambiar textos sin perder comentarios."""
import pytest
import yaml

from app.guiones import analizar, cambiar_texto, guardar_yaml
from app.proyectos import NoExiste, carpeta
from conftest import DATOS, cfg_de_prueba, cliente_de_prueba, proyecto_mini
from motor.estilo import REPO_ESTILOS, leer_tema

TEMA = leer_tema(REPO_ESTILOS / "fronteras")


@pytest.fixture
def cmini(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    return carpeta(cfg, proyecto_mini(cfg))


def test_analizar_lista_los_planos(cmini):
    a = analizar(cmini, TEMA)
    assert a["ok"] and a["error"] is None and a["resumen"][0].startswith("largo: 3 planos")
    assert [(p["bloque"], p["n"]) for p in a["planos"]] == [("largo", 1), ("largo", 2), ("largo", 3), ("short1", 1), ("short1", 2)]
    assert a["planos"][0]["t"] == "Esta es una casa pequeña en una colina." and a["planos"][0]["dibujos"] == ["casa"]


def test_error_nombra_el_plano(cmini):
    a = guardar_yaml(cmini, (cmini / "guion.yaml").read_text("utf-8").replace("Tenía diez ventanas de madera.", "Tenía 10 ventanas."), TEMA)
    assert not a["ok"] and "largo plano 2" in a["error"]


def test_yaml_roto(cmini):
    a = guardar_yaml(cmini, "titulo: [sin cerrar\n", TEMA)
    assert not a["ok"] and "línea" in a["error"]


def test_cambiar_texto_conserva_comentarios(cmini):
    y = "# fuente: Runciman, 1965\n" + (cmini / "guion.yaml").read_text("utf-8")
    (cmini / "guion.yaml").write_text(y, "utf-8")
    cambiar_texto(cmini, "largo", 2, "Tenía doce ventanas de roble.")
    nuevo = (cmini / "guion.yaml").read_text("utf-8")
    assert "# fuente: Runciman, 1965" in nuevo and "{t: " in nuevo
    d = yaml.safe_load(nuevo)
    assert d["largo"][1]["t"] == "Tenía doce ventanas de roble." and d["largo"][0]["t"] == "Esta es una casa pequeña en una colina."


def test_cambiar_texto_de_un_short(cmini):
    cambiar_texto(cmini, "short1", 2, "Tenía doce ventanas.")
    assert yaml.safe_load((cmini / "guion.yaml").read_text("utf-8"))["shorts"][0]["planos"][1]["t"] == "Tenía doce ventanas."


def test_plano_que_no_existe(cmini):
    with pytest.raises(NoExiste, match="No existe el plano 9 del largo"):
        cambiar_texto(cmini, "largo", 9, "x")


def test_api_del_guion(tmp_path):
    c = cliente_de_prueba(tmp_path); pid = c.post("/api/proyectos", json={"tema": "Casa", "estilo": "fronteras"}).json()["id"]
    y = (DATOS / "guion_mini" / "guion.yaml").read_text("utf-8")
    assert c.put(f"/api/proyectos/{pid}/guion", json={"yaml": y}).json()["ok"]
    r = c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 1, "texto": "Esta es una casa grande en una colina."})
    assert r.json()["planos"][0]["t"] == "Esta es una casa grande en una colina."
    assert c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 9, "texto": "x"}).status_code == 404


def test_los_avisos_siguen_los_ajustes(tmp_path):
    """Lo que ve la persona en Guion usa las fotos y la calidad elegidas en Ajustes."""
    c = cliente_de_prueba(tmp_path)
    cfg = c.app.state.cfg
    pid = proyecto_mini(cfg)
    texto = (carpeta(cfg, pid) / "guion.yaml").read_text("utf-8").replace(
        "plano: mapa, centro: [-74, 4], ancho: 20", 'plano: archivo, archivo: "File:Casa.jpg"')
    foto = "plano 3: es una foto de archivo y las fotos están apagadas en Ajustes"
    assert foto not in c.put(f"/api/proyectos/{pid}/guion", json={"yaml": texto}).json()["avisos"]
    cfg.fotos_archivo = False
    assert foto in c.get(f"/api/proyectos/{pid}/guion").json()["avisos"]
    assert foto in c.put(f"/api/proyectos/{pid}/guion", json={"yaml": texto}).json()["avisos"]
    assert foto in c.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 1, "texto": "Una casa."}).json()["avisos"]


@pytest.mark.parametrize("estilo", ["fronteras", "codigo"])
def test_el_ejemplo_de_un_short_se_puede_armar(tmp_path, estilo):
    from app.proyectos import nuevo
    c = cliente_de_prueba(tmp_path)
    cfg = c.app.state.cfg
    texto = c.get(f"/api/estilos/{estilo}/ejemplo?tipo=short").json()["yaml"]
    pid = nuevo(cfg, "Una casa", estilo, tipo="short")
    r = c.put(f"/api/proyectos/{pid}/guion", json={"yaml": texto}).json()
    assert r["ok"], r["error"]
    assert {p["bloque"] for p in r["planos"]} == {"short1"} and not any("largo" in a or "no se usan" in a for a in r["avisos"])
