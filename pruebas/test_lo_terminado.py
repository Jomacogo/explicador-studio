"""Un video terminado no se daña: ni por cambiar la voz en Ajustes, ni si se va la luz mientras Claude agrega shorts,
ni por seguir a mano, apagar las fotos o pegar un guion a destiempo."""
import json
import shutil
import time
from pathlib import Path

import pytest
import yaml

from app import automatico, proyectos, servidor
from app.trabajos import Cola
from conftest import DATOS, MOTOR_FALSO, RAIZ, cfg_de_prueba, cliente_de_prueba, config_claude_falso, esperar, sintetizar_falso
from motor import archivo, voz
from motor.estilo import leer_tema
from motor.explicador import Motor
from motor.guion import armar
from motores import perfiles
from test_sacar_shorts import _terminado, _yaml

F = RAIZ / "estilos" / "fronteras"
SIN_CUOTA = "Claude AI usage limit reached|"


# --- la voz de cada video ------------------------------------------------------------------------

@pytest.fixture
def grabar(tmp_path, monkeypatch):
    """Graba (de mentira) la voz del guion de prueba y devuelve qué párrafos se grabaron y con qué modelo."""
    c = tmp_path / "v"
    shutil.copytree(DATOS / "guion_auto", c)
    g, _ = armar(c, leer_tema(F))
    hechos = []

    def falso(items, v, carpeta, cfg, idioma="es"):
        pend = [i for i in items if not voz._vigente(i, v, v.huella)]
        hechos.extend((Path(i["wav"]).parent.parent.name, v.modelo) for i in pend)
        sintetizar_falso(pend, v, carpeta, cfg, idioma)
        return [json.loads(Path(i["wav"] + ".json").read_text("utf-8")) for i in items]
    monkeypatch.setattr(voz, "sintetizar", falso)

    def correr(modelo, cambiar=lambda g: None):
        cambiar(g)
        hechos.clear()
        Motor(F, g, c, cfg_de_prueba(tmp_path, voz_modelo=modelo)).voz()
        return set(hechos)
    return correr


def _otro_short(g):
    g["shorts"].append({**g["shorts"][0], "escenas": [{**e, "t": e["t"] + " Otra vez."} for e in g["shorts"][0]["escenas"]]})


def test_cambiar_la_voz_en_ajustes_no_regraba_lo_grabado(grabar):
    assert grabar("grande") == {("trabajo", "grande"), ("short1", "grande")}
    assert grabar("pequena") == set()


def test_un_short_nuevo_usa_la_voz_de_su_video(grabar, monkeypatch):
    grabar("grande")
    monkeypatch.setattr(perfiles, "faltan_voz", lambda cfg, hf_home=None: [] if cfg.voz_modelo == "grande" else ["otra"])
    assert grabar("pequena", _otro_short) == {("short2", "grande")}


def test_si_esa_voz_ya_no_esta_solo_lo_nuevo_usa_la_elegida(grabar, monkeypatch):
    grabar("grande")
    monkeypatch.setattr(perfiles, "faltan_voz", lambda cfg, hf_home=None: ["Qwen"] if cfg.voz_modelo == "grande" else [])
    assert grabar("pequena", _otro_short) == {("short2", "pequena")}
    assert grabar("pequena") == set()


def test_el_motor_de_voz_carga_el_modelo_de_la_voz(tmp_path, monkeypatch):
    """Aunque en Ajustes haya otro elegido: si no, los clips quedarían marcados con un modelo que no los hizo."""
    from conftest import tono_wav
    v, trabajos = voz.Voz("doc", tono_wav(tmp_path / "doc.wav", 1.0), "hola", "grande"), []
    cfg = cfg_de_prueba(tmp_path, voz_modelo="pequena", voz_python=Path(__file__))
    monkeypatch.setattr(voz.klein, "liberar", lambda cfg: None)

    def correr(orden, env=None):
        trabajos.append(json.loads(Path(orden[-1]).read_text("utf-8")))
        raise InterruptedError
    monkeypatch.setattr(voz.subprocess, "run", correr)
    with pytest.raises(InterruptedError):
        voz.sintetizar([{"texto": "hola", "wav": str(tmp_path / "p.wav")}], v, tmp_path, cfg)
    assert trabajos[0]["repo"] == perfiles.repo_voz("grande") and trabajos[0]["whisper"]["dispositivo"] == "cuda"


# --- un corte de luz mientras Claude agrega shorts -------------------------------------------------

def test_si_se_va_la_luz_al_sacar_shorts_el_video_vuelve_a_estar_como_antes(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, toca_largo=True, pausa_despues={"sacar_shorts": 30})
    pid, c = _terminado(cfg, cola)
    crudo, fecha = (c / "guion.yaml").read_bytes(), (c / "guion.yaml").stat().st_mtime_ns
    t = cola.agregar(pid, "sacar_shorts", {"cuantos": 1})
    limite = time.time() + 30
    while (c / "guion.yaml").read_bytes() == crudo:   # Claude ya escribió en el guion
        assert time.time() < limite, t.mensaje
        time.sleep(0.05)
    corte = tmp_path / "corte"                        # el disco tal como queda si el PC se apaga ahora
    shutil.copytree(cfg.datos, corte / "datos")
    cola.cancelar(t.id)
    while cola.actual() is not None:
        time.sleep(0.05)
    assert (c / "guion.yaml").read_bytes() == crudo and not _marca(c).exists()   # con el programa vivo, como siempre

    cfg2 = cfg_de_prueba(corte)
    c2 = proyectos.carpeta(cfg2, pid)
    assert (c2 / "guion.yaml").read_bytes() != crudo
    cola2 = Cola(cfg2, motor=MOTOR_FALSO)
    try:
        servidor.crear_app(cfg2, "ficha", 8765, cola=cola2)   # se vuelve a abrir el programa
        assert (c2 / "guion.yaml").read_bytes() == crudo and (c2 / "guion.yaml").stat().st_mtime_ns == fecha
        assert set(proyectos.leer(cfg2, pid)["estado"].values()) == {"hecho"} and not _marca(c2).exists()
        assert automatico.no_se_puede_sacar(cfg2, pid, 1) is None
        assert any("se cerró" in h["texto"] for h in automatico.hecho(c2))
    finally:
        cola2.apagar()


def _marca(c: Path) -> Path:
    return c / "trabajo" / "claude" / "sacando.json"


def test_al_terminar_bien_no_queda_nada_que_devolver(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    pid, c = _terminado(cfg, cola)
    assert esperar(cola.agregar(pid, "sacar_shorts", {"cuantos": 1}), 60).estado == "hecho"
    assert not _marca(c).exists()
    ahora = (c / "guion.yaml").read_bytes()
    automatico.recuperar(cfg)
    assert (c / "guion.yaml").read_bytes() == ahora


def _claves(c: Path) -> set:
    cl = json.loads((c / "proyecto.json").read_text("utf-8")).get("claude") or {}
    return {k for k, v in cl.items() if v is not None}


def test_un_video_ilegible_no_impide_abrir_el_programa(tmp_path, cfg_y_cola):
    cfg, cola = cfg_y_cola
    c = cfg.datos / "videos" / "roto"
    _marca(c).parent.mkdir(parents=True)
    _marca(c).write_text("{", "utf-8")
    (c / "proyecto.json").write_text(json.dumps({"tema": "x", "estilo": "no-existe", "claude": 5}), "utf-8")
    (c.parent / "suelto.txt").write_text("x", "utf-8")
    servidor.crear_app(cfg, "ficha", 8765, cola=cola)


# --- seguir a mano ---------------------------------------------------------------------------------

def test_terminar_los_shorts_a_mano_no_bloquea_pedir_mas(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, limite=f"{SIN_CUOTA}{int(time.time()) + 3600}", limite_encargo="elegir_dibujos")
    pid, c = _terminado(cfg, cola)
    assert esperar(cola.agregar(pid, "sacar_shorts", {"cuantos": 1}), 60).estado == "pausado"
    assert "a medias" in automatico.no_se_puede_sacar(cfg, pid, 1)
    cli = cliente_de_prueba(tmp_path, cola=cola)
    assert cli.post(f"/api/proyectos/{pid}/elegidos/al-azar").status_code < 300
    for tipo in ("voz", "revisar", "listo"):
        t = esperar(cola.agregar(pid, tipo), 60)
        assert t.estado == "hecho", t.mensaje
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None and "shorts_antes" not in _claves(c)
    b = cli.get(f"/api/biblioteca/{pid}").json()["sacar"]
    assert b["puede"] is True and b["a_medias"] is False


# --- las fotos apagadas ----------------------------------------------------------------------------

def _en_el_pc(foto: str, cache: Path) -> None:
    en = archivo.en_cache(foto, cache)
    en.parent.mkdir(parents=True, exist_ok=True)
    en.write_bytes(b"x")
    en.with_suffix(".json").write_text("{}", "utf-8")


def test_con_fotos_apagadas_valen_las_que_ya_se_bajaron(tmp_path, monkeypatch):
    monkeypatch.setattr(archivo, "info", lambda *a: pytest.fail("no se baja nada"))
    _en_el_pc("File:Casa.jpg", tmp_path)
    archivo.comprobar([{"t": "a", "archivo": "File:Casa.jpg"}], tmp_path, False, ["1"])
    with pytest.raises(archivo.FotosApagadas) as e:
        archivo.comprobar([{"t": "a", "archivo": "File:Casa.jpg"}, {"t": "b", "archivo": "File:Otra.jpg"}], tmp_path, False, ["1", "2"])
    assert "2" in str(e.value) and "1," not in str(e.value)


def test_sacar_shorts_avisa_de_las_fotos_antes_de_gastar_cuota(cfg_y_cola):
    cfg, cola = cfg_y_cola
    pid, c = _terminado(cfg, cola)
    g = json.loads((c / "guion.json").read_text("utf-8"))
    g["escenas"][0]["archivo"] = "File:Casa.jpg"
    (c / "guion.json").write_text(json.dumps(g), "utf-8")
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None
    cfg.fotos_archivo = False
    assert "fotos de archivo" in automatico.no_se_puede_sacar(cfg, pid, 1)
    assert automatico.para_sacar(cfg, pid)["aviso"] == automatico.FOTOS
    _en_el_pc("File:Casa.jpg", cfg.datos / "cache" / "commons")
    assert automatico.no_se_puede_sacar(cfg, pid, 1) is None


# --- pegar un guion mientras Claude escribe ----------------------------------------------------------

def test_no_se_pega_otro_guion_mientras_claude_trabaja_en_el(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    config_claude_falso(tmp_path, monkeypatch, pausa_despues={"sacar_shorts": 3})
    pid, c = _terminado(cfg, cola)
    cli = cliente_de_prueba(tmp_path, cola=cola)
    otro = yaml.safe_dump({**_yaml(c), "titulo": "Otro"}, allow_unicode=True, sort_keys=False)
    t = cola.agregar(pid, "sacar_shorts", {"cuantos": 1})
    r = cli.put(f"/api/proyectos/{pid}/guion", json={"yaml": otro})
    assert r.status_code == 409 and "Claude" in r.json()["mensaje"]
    assert cli.patch(f"/api/proyectos/{pid}/guion/plano", json={"bloque": "largo", "n": 1, "texto": "Otra cosa."}).status_code == 409
    assert esperar(t, 60).estado == "hecho" and _yaml(c)["titulo"] != "Otro"
    assert cli.put(f"/api/proyectos/{pid}/guion", json={"yaml": otro}).status_code == 200 and _yaml(c)["titulo"] == "Otro"
