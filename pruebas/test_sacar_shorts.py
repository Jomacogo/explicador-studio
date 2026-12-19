"""Sacar shorts de un video largo terminado: Claude agrega shorts; lo que ya había no cambia ni se vuelve a hacer."""
import json
import shutil
import time

import pytest
import yaml

from app import automatico, biblioteca, encargos, estimar, guiones, proyectos
from conftest import DATOS, cfg_de_prueba, cliente_de_prueba, config_claude_falso, esperar, llamadas_claude

ORIGINAL = (DATOS / "guion_auto" / "guion.yaml").read_text("utf-8")


def _yaml(c) -> dict:
    return yaml.safe_load((c / "guion.yaml").read_text("utf-8"))


def _terminado(cfg, cola, guion="guion_auto", shorts=1):
    """Un video largo de 1 short (o ninguno) hecho sin Claude, con sus capturas: todos los pasos hechos."""
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra", shorts=shorts)
    c = proyectos.carpeta(cfg, pid)
    y = yaml.safe_load((DATOS / guion / "guion.yaml").read_text("utf-8"))
    if shorts:
        shutil.copy(DATOS / guion / "guion.yaml", c / "guion.yaml")
    else:
        del y["shorts"]
        (c / "guion.yaml").write_text(yaml.safe_dump(y, allow_unicode=True, sort_keys=False), "utf-8")
    for tipo in ("todo", "revisar"):
        t = esperar(cola.agregar(pid, tipo), 60)
        assert t.estado == "hecho", t.mensaje
    assert set(proyectos.leer(cfg, pid)["estado"].values()) == {"hecho"}
    return pid, c


def _sacar(cola, pid, cuantos=1):
    return esperar(cola.agregar(pid, "sacar_shorts", {"cuantos": cuantos}), 60)


def _encargos(tmp_path):
    return [l["encargo"] for l in llamadas_claude(tmp_path)]


# --- el trabajo entero ---------------------------------------------------------------------------

def test_sacar_shorts_agrega_sin_tocar_el_largo(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, toca_largo=True)
    pid, c = _terminado(cfg, cola)
    antes, mini = _yaml(c), (c / "miniatura.png").read_bytes()
    t = _sacar(cola, pid)
    assert t.estado == "hecho", t.mensaje
    g = _yaml(c)
    assert len(g["shorts"]) == 2 and g["shorts"][1]["despues"] is True and "despues" not in g["shorts"][0]
    assert g["largo"] == antes["largo"] and g["shorts"][:1] == antes["shorts"] and g["miniatura"] == antes["miniatura"]
    assert {k: g["dibujos"][k] for k in antes["dibujos"]} == antes["dibujos"] and "pasto" in g["dibujos"]
    assert "# Guion de muestra" in (c / "guion.yaml").read_text("utf-8")   # los comentarios (las fuentes) siguen ahí
    assert (c / "short2.mp4").exists() and (c / "paquete_short2.json").exists() and (c / "miniatura.png").read_bytes() == mini
    assert set(proyectos.leer(cfg, pid)["estado"].values()) == {"hecho"}
    notas = [h["texto"] for h in automatico.hecho(c)]
    assert "Dejé como estaban el video largo y los shorts que ya había." in notas
    assert any(n.startswith("Saqué 1 short nuevo del video: «") for n in notas)


def test_no_rehace_lo_que_ya_estaba(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    pid, c = _terminado(cfg, cola)
    t = _sacar(cola, pid)
    assert t.estado == "hecho", t.mensaje
    reg = t.registro.read_text("utf-8")
    assert "El mapa que mostraba una CASA que nunca existió.mp4: ya estaba hecho" in reg
    assert "short1.mp4: ya estaba hecho" in reg and "listo short2.mp4" in reg and "miniatura" not in reg
    assert "imagen 2/2 pasto" in reg   # dos candidatos del dibujo nuevo y ninguno de los de antes
    assert json.loads((c / "elegidos.json").read_text("utf-8"))["casa"] == 11
    assert _encargos(tmp_path) == ["sacar_shorts", "elegir_dibujos", "revisar"]
    planos = json.loads((c / "trabajo" / "claude" / "cambiados.json").read_text("utf-8"))
    assert planos and all(p.startswith("short2:") for p in planos)
    assert t.dict()["fases"] == ["guion", "dibujos", "elegir", "voz", "revisar", "montaje"]


def test_un_guion_con_avisos_viejos_no_se_corrige(tmp_path, cfg_y_cola):
    """Los avisos que ya tenía el largo no se le devuelven a Claude: no puede tocar esa parte."""
    cfg, cola = cfg_y_cola
    pid, c = _terminado(cfg, cola, "guion_mini")
    t = _sacar(cola, pid, 2)
    assert t.estado == "hecho", t.mensaje
    assert "corregir" not in _encargos(tmp_path) and len(_yaml(c)["shorts"]) == 3


def test_un_video_sin_ningun_short(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, sacar_nada=True)
    pid, c = _terminado(cfg, cola, shorts=0)
    t = _sacar(cola, pid)
    assert t.estado == "error" and t.mensaje == "Claude no escribió ningún short nuevo. Prueba otra vez."
    config_claude_falso(tmp_path, monkeypatch)
    t = _sacar(cola, pid, 2)
    assert t.estado == "hecho", t.mensaje
    assert len(_yaml(c)["shorts"]) == 2 and (c / "short1.mp4").exists() and (c / "short2.mp4").exists()


def test_al_revisar_tampoco_cambia_el_largo(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, revisar={"bloque": "largo", "n": 3, "t": "Claude cambió el largo tres veces."})
    pid, c = _terminado(cfg, cola)
    largo = _yaml(c)["largo"]
    t = _sacar(cola, pid)
    assert t.estado == "hecho", t.mensaje
    assert _yaml(c)["largo"] == largo and "ya estaba hecho" in t.registro.read_text("utf-8")


# --- cuando no sale bien: el video queda como estaba ----------------------------------------------

@pytest.mark.parametrize("falla,mensaje", [
    ({"sacar_malo": True}, "El guion que escribió Claude no se puede armar:"),
    ({"sacar_nada": True}, "Claude no escribió ningún short nuevo. Prueba otra vez."),
])
def test_si_claude_falla_el_video_queda_como_estaba(tmp_path, cfg_y_cola, monkeypatch, falla, mensaje):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, **falla)
    pid, c = _terminado(cfg, cola)
    antes = (c / "guion.yaml").read_bytes()
    t = _sacar(cola, pid)
    assert t.estado == "error" and t.mensaje.startswith(mensaje)
    assert (c / "guion.yaml").read_bytes() == antes
    assert set(proyectos.leer(cfg, pid)["estado"].values()) == {"hecho"}
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None   # se puede volver a pedir


def test_cancelar_mientras_escribe_deja_el_video_como_estaba(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, pausa_despues={"sacar_shorts": 30})
    pid, c = _terminado(cfg, cola)
    antes = (c / "guion.yaml").read_bytes()
    t = cola.agregar(pid, "sacar_shorts", {"cuantos": 1})
    limite = time.time() + 20
    while (c / "guion.yaml").read_bytes() == antes:   # ya escribió el short y todavía no respondió
        assert time.time() < limite, t.mensaje
        time.sleep(0.05)
    cola.cancelar(t.id)
    while cola.actual() is not None:
        assert time.time() < limite
        time.sleep(0.05)
    assert t.estado == "cancelado" and (c / "guion.yaml").read_bytes() == antes
    assert set(proyectos.leer(cfg, pid)["estado"].values()) == {"hecho"}


def test_sin_cuota_al_empezar_se_vuelve_a_pedir(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    hasta = int(time.time()) + 3600
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{hasta}", limite_encargo="sacar_shorts")
    pid, c = _terminado(cfg, cola)
    t = _sacar(cola, pid)
    assert t.estado == "pausado" and "Vuelve a pedir los shorts después de las" in t.mensaje and t.reanudar_en is None
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None


def test_sin_cuota_a_medias_sigue_con_lo_que_escribio(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    hasta = int(time.time()) + 3600
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{hasta}", limite_encargo="elegir_dibujos")
    pid, c = _terminado(cfg, cola)
    largo = _yaml(c)["largo"]
    t = _sacar(cola, pid)
    assert t.estado == "pausado" and t.reanudar_en and len(_yaml(c)["shorts"]) == 2
    cli = cliente_de_prueba(tmp_path, cola=cola)
    assert cli.get(f"/api/proyectos/{pid}/claude").json()["seguir"] is True
    r = cli.post(f"/api/proyectos/{pid}/claude/sacar-shorts", json={"cuantos": 1})
    assert r.status_code == 409 and r.json()["mensaje"] == "Hay shorts nuevos a medias en este video: termínalos en Crear video."
    # vuelve la cuota: «Seguir con Claude» termina esos shorts, y el largo sigue protegido
    config_claude_falso(tmp_path, monkeypatch, revisar={"bloque": "largo", "n": 3, "t": "Claude cambió el largo tres veces."})
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "hecho", t.mensaje
    assert (c / "short2.mp4").exists() and _yaml(c)["largo"] == largo and "sacar_shorts" not in _encargos(tmp_path)[1:]
    assert cli.get(f"/api/proyectos/{pid}/claude").json()["seguir"] is False
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None


# --- cuándo se puede pedir -----------------------------------------------------------------------

def test_sin_largo_terminado_no_se_puede(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    cli = cliente_de_prueba(tmp_path, cola=cola)
    a_medias = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra", shorts=1)
    corto = proyectos.nuevo(cfg, "Otra casa", "fronteras", tipo="short")
    for pid in (a_medias, corto):
        r = cli.post(f"/api/proyectos/{pid}/claude/sacar-shorts", json={"cuantos": 1})
        assert r.status_code == 409 and r.json()["mensaje"] == "Primero termina el video largo."
    r = cli.post(f"/api/proyectos/{a_medias}/claude/sacar-shorts", json={"cuantos": 4})
    assert r.status_code == 422 and r.json()["mensaje"] == "Elige 1, 2 o 3 shorts."
    assert not cola.lista()


def test_maximo_seis_shorts_y_claude_listo(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    pid, c = _terminado(cfg, cola)
    cli = cliente_de_prueba(tmp_path, cola=cola)
    sacar = cli.get(f"/api/biblioteca/{pid}").json()["sacar"]
    assert sacar["puede"] and sacar["hasta"] == 3 and len(sacar["segundos"]) == 3 and sacar["segundos"] == sorted(sacar["segundos"])
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True)
    from app import claude
    claude._CACHE.clear()
    r = cli.post(f"/api/proyectos/{pid}/claude/sacar-shorts", json={"cuantos": 1})
    assert r.status_code == 409 and r.json()["mensaje"] == claude.estado(cola.exe_claude())["mensaje"]
    y = _yaml(c)
    y["shorts"] = [json.loads(json.dumps(y["shorts"][0])) for _ in range(5)]
    (c / "guion.yaml").write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
    for tipo in ("todo", "revisar"):
        t = esperar(cola.agregar(pid, tipo), 60)
        assert t.estado == "hecho", t.mensaje
    r = cli.post(f"/api/proyectos/{pid}/claude/sacar-shorts", json={"cuantos": 2})
    assert r.status_code == 409 and r.json()["mensaje"] == "Este video ya tiene 5 shorts; el máximo es 6."
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None
    assert cli.get(f"/api/biblioteca/{pid}").json()["sacar"]["hasta"] == 1


def test_una_carpeta_ajena_no_ofrece_sacar_shorts(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path)
    monkeypatch.setattr(biblioteca, "_ffprobe", lambda *a: 61.0)
    c = proyectos.videos(cfg) / "ajena"; c.mkdir(parents=True)
    (c / "Casa.mp4").write_bytes(b"x")
    assert biblioteca.detalle(cfg, "ajena")["sacar"]["puede"] is False


# --- el encargo ----------------------------------------------------------------------------------

def test_encargo_nombra_las_capturas_y_el_tope(tmp_path):
    cfg = cfg_de_prueba(tmp_path)
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra", shorts=1)
    c = proyectos.carpeta(cfg, pid)
    shutil.copy(DATOS / "guion_auto" / "guion.yaml", c / "guion.yaml")
    (c / "trabajo" / "short1").mkdir(parents=True)
    (c / "trabajo" / "revision_1.jpg").write_bytes(b"x"); (c / "trabajo" / "short1" / "revision_1.jpg").write_bytes(b"x")
    p = proyectos.leer(cfg, pid)
    e = encargos.preparar(cfg, c, p, "sacar_shorts", cuantos=2)
    assert "Saca 2 shorts nuevos de este video." in e.pedido and "- trabajo/revision_1.jpg" in e.pedido
    assert "trabajo/short1/" not in e.pedido   # se miran los planos del largo
    assert "Puedes agregar como mucho 8 dibujos nuevos." in e.pedido
    assert "No cambies «largo», los shorts que ya hay ni los dibujos que ya existen." in e.pedido
    instr = e.instrucciones.read_text("utf-8")
    assert "# Encargo: sacar shorts" in instr and "## Misterio" in instr and "{LARGO}" in instr
    assert "Saca 1 short nuevo de este video." in encargos.preparar(cfg, c, p, "sacar_shorts", cuantos=1).pedido
    assert str(tmp_path) not in e.pedido


def test_encargo_con_liviana_respeta_el_tope(tmp_path):
    cfg = cfg_de_prueba(tmp_path, dibujos_calidad="liviana")
    pid = proyectos.nuevo(cfg, "Una casa", "fronteras", duracion="muestra", shorts=1)
    c, p = proyectos.carpeta(cfg, pid), proyectos.leer(cfg, pid)
    y = yaml.safe_load(ORIGINAL)
    for n, texto in ((14, "Puedes agregar como mucho 1 dibujo nuevo."), (15, "No agregues dibujos nuevos: usa los que ya hay.")):
        y["dibujos"] = {f"d{k}": {"p": "a house"} for k in range(n)}
        (c / "guion.yaml").write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")
        pedido = encargos.preparar(cfg, c, p, "sacar_shorts", cuantos=2).pedido
        assert texto in pedido and "Dibujos nuevos: como mucho" not in pedido


def test_tarda_menos_que_un_video_entero():
    g = estimar.g_aproximado(1050, 2)
    uno, tres = (sum(s for _, s in estimar.fases_sacar_shorts(g, n)) for n in (1, 3))
    assert 0 < uno < tres < estimar.video_medio_s("completa", "grande")


# --- lo único que Claude puede agregar -----------------------------------------------------------

NUEVO = {"titulo": "Uno nuevo", "descripcion": "¿Y tú? {LARGO}", "gancho": "UNO NUEVO",
         "planos": [{"t": "Nadie vio el pasto.", "im": "pasto"}, {"t": "Ni la casa.", "im": "casa"}]}


def _con(cambiar) -> str:
    y = yaml.safe_load(ORIGINAL)
    cambiar(y)
    return yaml.safe_dump(y, allow_unicode=True, sort_keys=False)


def _quedo(ahora, cuantos=1):
    texto, nuevos, toco = guiones.solo_lo_nuevo(ORIGINAL, ahora, cuantos)
    y, o = yaml.safe_load(texto), yaml.safe_load(ORIGINAL)
    assert y["largo"] == o["largo"] and y["shorts"][:1] == o["shorts"] and y["titulo"] == o["titulo"]
    assert {k: y["dibujos"][k] for k in o["dibujos"]} == o["dibujos"]
    return y, nuevos, toco


def test_solo_agregar_conserva_lo_que_escribio_claude():
    ahora = ORIGINAL + "  # fuente: el primer mapa\n  - {titulo: Nuevo, descripcion: '¿Sí?', gancho: YA, planos: [{t: Una casa., im: casa}]}\n"
    texto, nuevos, toco = guiones.solo_lo_nuevo(ORIGINAL, ahora, 1)
    assert nuevos == 1 and not toco and "# fuente: el primer mapa" in texto
    assert yaml.safe_load(texto)["shorts"][1]["despues"] is True
    assert guiones.solo_lo_nuevo(ORIGINAL, texto, 1) == (texto, 1, False)   # la segunda vez no cambia nada


def test_vuelven_el_largo_los_shorts_y_los_dibujos_de_antes():
    def cambiar(y):
        y["titulo"], y["largo"][0]["t"], y["extra"] = "Otro título", "Otra cosa.", 1
        y["shorts"][0]["planos"][0]["t"] = "Cambiado."
        y["dibujos"]["casa"]["p"] = "a red house"; y["dibujos"]["pasto"] = {"p": "green grass"}
        y["shorts"].append(NUEVO)
    y, nuevos, toco = _quedo(_con(cambiar))
    assert nuevos == 1 and toco and len(y["shorts"]) == 2 and y["shorts"][1] == {**NUEVO, "despues": True}
    assert y["dibujos"]["pasto"] == {"p": "green grass"} and "extra" not in y


@pytest.mark.parametrize("cambiar,toco", [
    (lambda y: y["shorts"].insert(0, NUEVO), True),                       # lo puso al principio
    (lambda y: y.update(shorts=[NUEVO]), True),                           # borró el que había
    (lambda y: y["shorts"].extend([NUEVO, {**NUEVO, "titulo": "Otro"}]), False),   # escribió uno de más
])
def test_un_solo_short_nuevo_y_al_final(cambiar, toco):
    def con_dibujo(y):
        cambiar(y); y["dibujos"]["pasto"] = {"p": "green grass"}
    y, nuevos, t = _quedo(_con(con_dibujo))
    assert nuevos == 1 and t is toco and len(y["shorts"]) == 2 and y["shorts"][1]["titulo"] == "Uno nuevo"


def test_un_video_sin_shorts_tambien():
    o = yaml.safe_load(ORIGINAL); del o["shorts"]
    antes = yaml.safe_dump(o, allow_unicode=True, sort_keys=False)
    ahora = yaml.safe_dump({**o, "titulo": "Otro", "shorts": [NUEVO], "dibujos": {**o["dibujos"], "pasto": {"p": "grass"}}}, allow_unicode=True)
    texto, nuevos, toco = guiones.solo_lo_nuevo(antes, ahora, 1)
    assert nuevos == 1 and toco and yaml.safe_load(texto) == {**o, "shorts": [{**NUEVO, "despues": True}], "dibujos": {**o["dibujos"], "pasto": {"p": "grass"}}}


def test_sin_los_shorts_a_medias():
    """Para seguir después de una pausa: el guion sin los shorts nuevos ni los dibujos que solo usan ellos."""
    def cambiar(y):
        y["dibujos"]["pasto"] = {"p": "green grass"}; y["shorts"].append({**NUEVO, "despues": True})
    y = yaml.safe_load(guiones.sin_shorts_desde(_con(cambiar), 1))
    assert y == yaml.safe_load(ORIGINAL)
    assert guiones.sin_shorts_desde(ORIGINAL, 1) == ORIGINAL
