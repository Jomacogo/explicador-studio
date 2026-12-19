"""Encargos para Claude: lo que se le deja en la carpeta, lo que se le pide y cómo se revisa lo que responde."""
import json

from app import encargos, proyectos
from conftest import cfg_de_prueba, proyecto_mini


def test_preparar_guion_deja_todo_en_la_carpeta(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "La muralla", "fronteras", duracion="corto", shorts=2, area="historia")
    c = proyectos.carpeta(cfg, pid)
    e = encargos.preparar(cfg, c, proyectos.leer(cfg, pid), "guion")
    assert e.pedido.splitlines()[0] == "Encargo: guion"
    for x in ["La muralla", "historia", "450", "550", "2 shorts", "trabajo/claude/ejemplo.yaml"]:
        assert x in e.pedido, x
    assert e.instrucciones == c / "trabajo" / "claude" / "instrucciones_guion.md"
    assert "| mapa |" in e.instrucciones.read_text("utf-8") and "quédate" in e.instrucciones.read_text("utf-8")
    assert (c / "trabajo" / "claude" / "ejemplo.yaml").exists() and e.esquema is None
    assert str(cfg.datos) not in e.pedido and str(tmp_path) not in e.pedido


def test_preparar_cada_encargo(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyecto_mini(cfg)
    c = proyectos.carpeta(cfg, pid)
    p = proyectos.leer(cfg, pid)
    cl = c / "trabajo" / "claude"
    (c / "trabajo" / "dibujos").mkdir(parents=True)
    (c / "trabajo" / "dibujos" / "hoja_1.jpg").write_bytes(b"x")
    (c / "trabajo" / "short1").mkdir()
    (c / "trabajo" / "short1" / "revision_1.jpg").write_bytes(b"x")
    for n in ("miniatura.png", "miniatura_v2.png"):
        (c / n).write_bytes(b"x")
    proyectos.marcar_a_mano(cfg, pid, dibujos=["rio"], planos=[{"bloque": "largo", "n": 1, "t": "Mío."}])
    p = proyectos.leer(cfg, pid)

    e = encargos.preparar(cfg, c, p, "tema")
    assert e.esquema == encargos.ESQUEMAS["tema"] and (cl / "ya_hechos.txt").exists()

    e = encargos.preparar(cfg, c, p, "corregir", avisos=["largo: 3 palabras; la meta es 120-160"])
    assert "trabajo/claude/avisos.txt" in e.pedido and "120-160" in (cl / "avisos.txt").read_text("utf-8")
    assert "| mapa |" in e.instrucciones.read_text("utf-8")

    e = encargos.preparar(cfg, c, p, "elegir_dibujos", candidatos={"casa": [11, 12], "rio": [11, 12]})
    assert "trabajo/dibujos/hoja_1.jpg" in e.pedido
    assert json.loads((cl / "candidatos.json").read_text("utf-8")) == {"casa": [11, 12], "rio": [11, 12]}
    assert json.loads((cl / "fijos.json").read_text("utf-8")) == {"dibujos": ["rio"], "planos": [{"bloque": "largo", "n": 1, "t": "Mío."}]}

    e = encargos.preparar(cfg, c, p, "revisar", cambiados=["largo:2", "short1:1"])
    assert "trabajo/short1/revision_1.jpg" in e.pedido and json.loads((cl / "cambiados.json").read_text("utf-8")) == ["largo:2", "short1:1"]
    assert "Mira las capturas" in e.instrucciones.read_text("utf-8") or "capturas" in e.instrucciones.read_text("utf-8")

    e = encargos.preparar(cfg, c, p, "miniatura")
    assert "miniatura.png" in e.pedido and "miniatura_v2.png" in e.pedido

    e = encargos.preparar(cfg, c, p, "cambio", pedido="Más corto el gancho", bloque="short1", n=2)
    assert "Pedido: Más corto el gancho" in e.pedido and "Plano: short1 2" in e.pedido
    assert (cl / "pedido.txt").read_text("utf-8").strip() == "Más corto el gancho"
    for nombre in encargos.NOMBRES:
        assert str(tmp_path) not in encargos.preparar(cfg, c, p, nombre, pedido="x", cuantos=1).pedido


def test_esquemas_cerrados():
    for nombre, esq in encargos.ESQUEMAS.items():
        assert nombre in encargos.NOMBRES
        if esq is not None:
            assert esq["additionalProperties"] is False and set(esq["required"]) == set(esq["properties"])
    assert encargos.ESQUEMAS["guion"] is None and encargos.ESQUEMAS["corregir"] is None


def test_validar_eleccion_ignora_lo_que_no_existe_y_los_fijos():
    datos = {"elegidos": {"casa": 12, "rio": 11, "x": 11, "torre": 99}, "rehacer": ["torre", "nada", "rio"],
             "motivos": {"casa": "la 11 tiene brazos de más", "x": "?"}}
    cands = {"casa": [11, 12], "rio": [11, 12], "torre": [11, 12]}
    assert encargos.validar_eleccion(datos, cands, {"rio"}) == ({"casa": 12}, ["torre"], {"casa": "la 11 tiene brazos de más"})
    assert encargos.validar_eleccion("no es un dict", cands, set()) == ({}, [], {})


def test_validar_miniatura():
    arch = ["miniatura.png", "miniatura_v2.png", "miniatura_v3.png"]
    assert encargos.validar_miniatura({"elegida": "miniatura_v3.png", "por_que": "x"}, arch) == "miniatura_v3.png"
    assert encargos.validar_miniatura({"elegida": "../x.png"}, arch) is None
    assert encargos.validar_miniatura(None, arch) is None


def test_cambiados_contra_lo_ya_revisado(tmp_path):
    g = {"escenas": [{"t": "a", "_dibujos": ["casa"]}, {"t": "b"}], "shorts": [{"escenas": [{"t": "c"}]}]}
    assert encargos.cambiados(tmp_path, g) == ["largo:1", "largo:2", "short1:1"]
    encargos.guardar_revisado(tmp_path, g)
    g["escenas"][1]["t"] = "b nuevo"
    assert encargos.cambiados(tmp_path, g) == ["largo:2"]
    g["escenas"][0]["titulo"] = "OTRO TÍTULO"   # cambia lo que se ve aunque la frase sea la misma
    assert encargos.cambiados(tmp_path, g) == ["largo:1", "largo:2"]


def test_textos_fijos_perdidos():
    g = {"escenas": [{"t": "uno"}, {"t": "dos cambiado"}], "shorts": []}
    fijos = [{"bloque": "largo", "n": 1, "t": "uno"}, {"bloque": "largo", "n": 2, "t": "dos"}]
    assert encargos.textos_fijos_perdidos(g, fijos) == [{"bloque": "largo", "n": 2, "t": "dos"}]
    assert encargos.textos_fijos_perdidos(g, [{"bloque": "short3", "n": 1, "t": "x"}]) == [{"bloque": "short3", "n": 1, "t": "x"}]


def test_ya_hechos_sin_repetidos(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    proyecto_mini(cfg, "Tema A")
    proyecto_mini(cfg, "Tema A")
    proyectos.nuevo(cfg, "", "fronteras", aleatorio=True)
    assert encargos.ya_hechos(cfg).count("Tema A") == 1 and "" not in encargos.ya_hechos(cfg)


def test_encargo_de_guion_dice_fotos_y_tope(tmp_path):
    cfg = cfg_de_prueba(tmp_path, fotos_archivo=False, dibujos_calidad="liviana")
    pid = proyecto_mini(cfg)
    c, p = proyectos.carpeta(cfg, pid), proyectos.leer(cfg, pid)
    for nombre, datos in (("guion", {}), ("corregir", {"avisos": ["x"]}), ("revisar", {}), ("cambio", {"pedido": "otro final"})):
        pedido = encargos.preparar(cfg, c, p, nombre, **datos).pedido.splitlines()
        assert "Fotos de archivo: no uses planos «archivo» (están apagadas)." in pedido, nombre
        assert "Dibujos nuevos: como mucho 15." in pedido, nombre


def test_encargo_de_guion_no_dice_nada_si_no_hace_falta(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyecto_mini(cfg)
    pedido = encargos.preparar(cfg, proyectos.carpeta(cfg, pid), proyectos.leer(cfg, pid), "guion").pedido
    assert "apagadas" not in pedido and "como mucho" not in pedido


def test_encargo_de_guion_de_un_short(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "El pueblo que cruza Canadá", "fronteras", tipo="short")
    c, p = proyectos.carpeta(cfg, pid), proyectos.leer(cfg, pid)
    formato = "Formato: solo un short vertical de 40-55 s (80-130 palabras). No escribas «largo» ni «miniatura»."
    e = encargos.preparar(cfg, c, p, "guion")
    assert formato in e.pedido.splitlines() and "Largo:" not in e.pedido and "Shorts:" not in e.pedido
    assert "## Si es solo un short" in e.instrucciones.read_text("utf-8")
    for nombre, datos in (("corregir", {"avisos": ["x"]}), ("revisar", {}), ("cambio", {"pedido": "otro final"})):
        assert formato in encargos.preparar(cfg, c, p, nombre, **datos).pedido.splitlines(), nombre
    largo = proyectos.nuevo(cfg, "Otro", "fronteras", duracion="medio")
    assert "Formato:" not in encargos.preparar(cfg, proyectos.carpeta(cfg, largo), proyectos.leer(cfg, largo), "guion").pedido
