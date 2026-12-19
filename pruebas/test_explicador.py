import json
import shutil

import pytest

from conftest import DATOS, cfg_de_prueba
from motor import explicador, klein, voz
from motor.estilo import REPO_ESTILOS, leer_tema
from motor.explicador import Motor, cortes_trozos, ejecutar
from motor.guion import armar
from motor.narrador import POSES

F = REPO_ESTILOS / "fronteras"
MED = {"w": 400, "h": 300, "src": "file:///x.png"}
NARRADOR_FALSO = {f"narrador/{p}": MED for p in POSES}


def palabras_de(e, s):
    return [{"w": w, "s": s + 0.3 * k, "e": s + 0.3 * k + 0.25} for k, w in enumerate(e["t"].split())]


def voz_falsa(escenas, *a, **k):
    return [{"i": i, "t": e["t"], "s": i * 2.0, "e": i * 2.0 + 2, "palabras": palabras_de(e, i * 2.0)} for i, e in enumerate(escenas)]


@pytest.fixture
def mini(tmp_path):
    carpeta = tmp_path / "Mis vídeos ñ" / "v"
    shutil.copytree(DATOS / "guion_mini", carpeta)
    g, _ = armar(carpeta, leer_tema(F))
    return carpeta, g


def test_montaje_json_del_short_usa_dibujos_verticales(tmp_path, monkeypatch, mini):
    carpeta, g = mini
    mot = Motor(F, g, carpeta, cfg_de_prueba(tmp_path))
    monkeypatch.setattr(mot, "medidas", lambda: {"casa": MED, "casa__v": MED, **NARRADOR_FALSO})
    monkeypatch.setattr(voz, "voz_parrafos", voz_falsa)
    f, m = mot.montaje(g["shorts"][0], carpeta / "trabajo" / "short1", "short")
    assert (m["W"], m["H"]) == (1080, 1920) and "casa__v" in m["medidas"] and m["gancho"] == g["shorts"][0]["gancho"].upper()
    assert json.loads(f.read_text("utf-8"))["total"] == m["total"]
    assert m["tema"]["fuente_url"].startswith("file:")


def test_montaje_del_largo_trae_el_mapa(tmp_path, monkeypatch, mini):
    carpeta, g = mini
    mot = Motor(F, g, carpeta, cfg_de_prueba(tmp_path))
    monkeypatch.setattr(mot, "medidas", lambda: {"casa": MED, "casa__v": MED, **NARRADOR_FALSO})
    monkeypatch.setattr(voz, "voz_parrafos", voz_falsa)
    _, m = mot.montaje(g, carpeta / "trabajo", "largo")
    assert (m["W"], m["H"]) == (1920, 1080) and "casa__v" not in m["medidas"]
    assert next(p for p in m["planos"] if p["plano"] == "mapa")["_mapa"]


def test_falta_un_dibujo_se_explica(tmp_path, monkeypatch, mini):
    carpeta, g = mini
    mot = Motor(F, g, carpeta, cfg_de_prueba(tmp_path))
    monkeypatch.setattr(mot, "medidas", lambda: dict(NARRADOR_FALSO))
    monkeypatch.setattr(voz, "voz_parrafos", voz_falsa)
    with pytest.raises(RuntimeError, match="«casa»"):
        mot.montaje(g, carpeta / "trabajo", "largo")


@pytest.mark.parametrize("n,p,esperado", [(1000, 3, [0, 333, 667, 1000]), (899, 3, [0, 899]), (3000, 1, [0, 3000])])
def test_cortes_trozos(n, p, esperado):
    assert cortes_trozos(n, p) == esperado


def test_preparar_sigue_el_orden_de_siempre(tmp_path, monkeypatch, mini):
    carpeta, g = mini
    g["miniatura"] = {"texto": ["A"], "fondo": "x", "personajes": []}
    pasos = []
    monkeypatch.setattr(explicador.archivo, "comprobar", lambda *a: pasos.append("comprobar"))
    monkeypatch.setattr(Motor, "dibujar", lambda self, semillas=None: pasos.append(f"dibujar {semillas}"))
    monkeypatch.setattr(klein, "cerrar", lambda cfg: pasos.append("cerrar"))
    monkeypatch.setattr(klein, "liberar", lambda cfg: pasos.append("liberar"))
    monkeypatch.setattr(explicador.miniatura, "miniatura", lambda m, c, e, t, cfg: pasos.append("miniatura") or [])
    monkeypatch.setattr(Motor, "voz", lambda self: pasos.append("voz"))
    ejecutar(F, g, carpeta, "preparar", cfg_de_prueba(tmp_path))
    assert pasos == ["comprobar", "dibujar None", "cerrar", "miniatura", "cerrar", "liberar", "voz"]


def test_dibujos_con_semillas_dadas(tmp_path, monkeypatch, mini):
    carpeta, g = mini
    pasos = []
    monkeypatch.setattr(explicador.archivo, "comprobar", lambda *a: None)
    monkeypatch.setattr(Motor, "dibujar", lambda self, semillas=None: pasos.append(semillas) or [])
    monkeypatch.setattr(klein, "cerrar", lambda cfg: pasos.append("cerrar"))
    monkeypatch.setattr(explicador.dibujos, "hojas", lambda trab, carpeta: [])
    ejecutar(F, g, carpeta, "dibujos", cfg_de_prueba(tmp_path), ("21", "22"))
    assert pasos == [(21, 22), "cerrar"]


def test_paquetes_sin_largo_se_explica(tmp_path, mini):
    carpeta, g = mini
    with pytest.raises(RuntimeError, match="falta el largo"):
        ejecutar(F, g, carpeta, "paquetes", cfg_de_prueba(tmp_path))


@pytest.mark.lento
def test_short_de_punta_a_punta_sin_tarjeta(tmp_path, monkeypatch, mini, capsys):
    import cv2
    from PIL import Image
    from conftest import tono_wav
    carpeta, g = mini
    mot = Motor(F, g, carpeta, cfg_de_prueba(tmp_path))
    png = tmp_path / "casa.png"; Image.new("RGBA", (400, 300), (180, 60, 60, 255)).save(png)
    narr = json.loads((F / "narrador" / "medidas.json").read_text("utf-8"))
    med = {"casa": {"w": 400, "h": 300, "src": png.as_uri()}, "casa__v": {"w": 400, "h": 300, "src": png.as_uri()},
           **{f"narrador/{k}": {**v, "src": (F / "narrador" / f"{k}.png").as_uri()} for k, v in narr.items()}}
    monkeypatch.setattr(mot, "medidas", lambda: med)
    monkeypatch.setattr(voz, "voz_parrafos", voz_falsa)
    tono_wav(carpeta / "trabajo" / "short1" / "voz" / "voz.wav", 4.0, 48000)
    mot.shorts()
    v = cv2.VideoCapture(str(carpeta / "short1.mp4"))
    assert (v.get(cv2.CAP_PROP_FRAME_WIDTH), v.get(cv2.CAP_PROP_FRAME_HEIGHT)) == (1080, 1920)
    assert abs(v.get(cv2.CAP_PROP_FRAME_COUNT) / 30 - 4.6) < 0.1
    v.release()
    capsys.readouterr()
    mot.shorts()
    assert "ya estaba hecho" in capsys.readouterr().out


def test_sin_ffmpeg_se_explica_antes_de_empezar(tmp_path, monkeypatch, mini):
    from motor.montaje.render import FaltaComponente
    carpeta, g = mini
    monkeypatch.setattr(klein, "liberar", lambda cfg: pytest.fail("no debía empezar"))
    with pytest.raises(FaltaComponente, match="ffmpeg"):
        ejecutar(F, g, carpeta, "preparar", cfg_de_prueba(tmp_path, ffmpeg="no-existe-ffmpeg"))
    with pytest.raises(FaltaComponente, match="ffprobe"):
        ejecutar(F, g, carpeta, "largo", cfg_de_prueba(tmp_path, ffprobe="no-existe-ffprobe"))


def test_dibujos_solo_pasa_los_nombres(tmp_path, monkeypatch, mini):
    carpeta, g = mini
    visto = []
    monkeypatch.setattr(explicador.archivo, "comprobar", lambda *a: None)
    monkeypatch.setattr(Motor, "dibujar", lambda self, semillas=None, solo=None: visto.append((semillas, solo)) or [])
    monkeypatch.setattr(klein, "cerrar", lambda cfg: None)
    monkeypatch.setattr(explicador.dibujos, "hojas", lambda trab, carpeta: [])
    ejecutar(F, g, carpeta, "dibujos", cfg_de_prueba(tmp_path), ("13", "14"), solo=("casa__v",))
    assert visto == [((13, 14), ("casa__v",))]


# --- fotos de archivo apagadas ------------------------------------------------------------------------------------------

APAGADAS = "Las fotos de archivo están apagadas en Ajustes. Cambia estos planos o enciéndelas: "


@pytest.fixture
def sin_bajar(monkeypatch):
    from motor import archivo
    monkeypatch.setattr(archivo, "descargar", lambda *a: pytest.fail("bajó una foto"))
    return archivo


def _con_fotos(carpeta):
    import yaml
    f = carpeta / "guion.yaml"
    y = yaml.safe_load(f.read_text("utf-8"))
    foto = {"plano": "archivo", "archivo": "File:Casa.jpg"}
    y["largo"][2] = {"t": y["largo"][2]["t"], **foto}
    y["shorts"][0]["planos"][1] = {"t": y["shorts"][0]["planos"][1]["t"], **foto}
    f.write_text(yaml.safe_dump(y, allow_unicode=True), "utf-8")


def test_comprobar_no_baja_nada_con_fotos_apagadas(tmp_path, sin_bajar):
    with pytest.raises(ValueError) as e:
        sin_bajar.comprobar([{"t": "a"}, {"t": "b"}, {"t": "c", "archivo": "File:Casa.jpg"}], tmp_path, fotos=False)
    assert str(e.value) == APAGADAS + "3."
    sin_bajar.comprobar([{"t": "a"}], tmp_path, fotos=False)   # sin fotos, se sigue


def test_el_motor_se_detiene_antes_de_dibujar_y_lo_dice(tmp_path, mini, sin_bajar, monkeypatch, capsys):
    from motor import __main__ as cli
    carpeta, _ = mini
    _con_fotos(carpeta)
    cfg = cfg_de_prueba(tmp_path, fotos_archivo=False)
    monkeypatch.setattr(cli.config, "cargar", lambda: cfg)
    monkeypatch.setattr(klein, "arrancar", lambda cfg: pytest.fail("prendió el motor de dibujo"))
    assert cli.main(["dibujos", str(carpeta), "--estilo", "fronteras"]) == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert err[-1] == APAGADAS + "3, short 1 plano 2."   # la última línea es la que ve la persona
    assert any(a == "aviso: plano 3: es una foto de archivo y las fotos están apagadas en Ajustes" for a in err)


def test_el_montaje_tampoco_baja_fotos_apagadas(tmp_path, mini, sin_bajar):
    carpeta, _ = mini
    _con_fotos(carpeta)
    g, _ = armar(carpeta, leer_tema(F))
    mot = Motor(F, g, carpeta, cfg_de_prueba(tmp_path, fotos_archivo=False))
    with pytest.raises(ValueError, match="apagadas en Ajustes"):
        mot._foto(g["escenas"][2])


# --- solo un short ------------------------------------------------------------------------------------------------------

def test_el_motor_hace_solo_el_short(tmp_path, monkeypatch):
    """`todo` de un short: ni miniatura ni largo; el paquete es solo el del short."""
    from motor import __main__ as cli
    carpeta = tmp_path / "corto"
    shutil.copytree(DATOS / "guion_short", carpeta)
    (carpeta / "proyecto.json").write_text(json.dumps({"tema": "x", "opciones": {"tipo": "short", "shorts": 1}}), "utf-8")
    pasos, bloques = [], []
    monkeypatch.setattr(cli.config, "cargar", lambda: cfg_de_prueba(tmp_path))
    monkeypatch.setattr(Motor, "dibujar", lambda self, semillas=None: pasos.append("dibujar"))
    monkeypatch.setattr(klein, "cerrar", lambda cfg: None)
    monkeypatch.setattr(klein, "liberar", lambda cfg: None)
    monkeypatch.setattr(explicador.miniatura, "miniatura", lambda *a: pytest.fail("hizo una miniatura"))
    monkeypatch.setattr(Motor, "voz", lambda self: pasos.append("voz") or bloques.extend(r for _, _, r in self._bloques()))
    monkeypatch.setattr(Motor, "render", lambda self, b, w, r, dst: pasos.append(f"render {dst.name}"))
    monkeypatch.setattr(Motor, "montaje", lambda self, b, w, r: (w.mkdir(parents=True, exist_ok=True), (w / "m.json").write_text("{}"))[:0] or (w / "m.json", {}))
    assert cli.main(["todo", str(carpeta), "--estilo", "fronteras"]) == 0
    assert pasos == ["dibujar", "voz", "render short1.mp4"] and bloques == ["short"]
    assert sorted(f.name for f in carpeta.glob("paquete_*.json")) == ["paquete_short1.json"]
    pq = json.loads((carpeta / "paquete_short1.json").read_text("utf-8"))
    assert pq["archivo"] == "short1.mp4" and pq["etiquetas"] == ["mapas", "misterios", "casa fantasma"]


def test_lo_que_ya_estaba_hecho_queda_al_dia(tmp_path, monkeypatch, mini):
    """El guion cambió solo en un short: el largo no se monta otra vez, pero deja de contar como viejo."""
    import os
    carpeta, g = mini
    mot = Motor(F, g, carpeta, cfg_de_prueba(tmp_path))
    f = tmp_path / "montaje.json"; f.write_text("{}")
    monkeypatch.setattr(mot, "montaje", lambda *a: (f, {}))
    monkeypatch.setattr(mot, "render", lambda b, w, r, dst: dst.write_bytes(b"video"))
    dst = mot.largo(carpeta / "L.mp4")
    os.utime(dst, (1000, 1000))
    monkeypatch.setattr(mot, "render", lambda *a: pytest.fail("lo volvió a montar"))
    mot.largo(dst)
    assert dst.stat().st_mtime > 1000
