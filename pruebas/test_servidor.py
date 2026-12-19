"""Servidor local: ficha de sesión, guardia de host y origen, estado y pantallas."""
from fastapi.testclient import TestClient

from app.servidor import crear_app
from conftest import cfg_de_prueba, cliente_de_prueba


def _app(tmp_path, **kw):
    return TestClient(crear_app(cfg_de_prueba(tmp_path), "f1", 8765, **kw), base_url="http://127.0.0.1:8765")


def test_sin_ficha_no_entra(tmp_path):
    assert _app(tmp_path).get("/api/estado").status_code == 401


def test_ficha_en_la_url_deja_cookie_y_redirige(tmp_path):
    c = _app(tmp_path)
    r = c.get("/?t=f1", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    galleta = r.headers["set-cookie"].lower()
    assert "ficha_8765=f1" in galleta and "httponly" in galleta and "samesite=strict" in galleta
    assert c.get("/api/estado").status_code == 200


def test_ficha_equivocada(tmp_path):
    assert _app(tmp_path).get("/?t=otra", follow_redirects=False).status_code == 401


def test_host_ajeno_rechazado(tmp_path):          # otra página que apunta su dominio a 127.0.0.1
    assert cliente_de_prueba(tmp_path).get("/api/estado", headers={"host": "malo.com:8765"}).status_code == 400


def test_origen_ajeno_rechazado(tmp_path):
    assert cliente_de_prueba(tmp_path).get("/api/estado", headers={"origin": "https://malo.com"}).status_code == 403


def test_hola_sin_ficha(tmp_path):
    assert _app(tmp_path).get("/api/hola").json()["app"] == "explicador-studio"


def test_estado_dice_que_falta(tmp_path):
    j = cliente_de_prueba(tmp_path).get("/api/estado").json()
    assert j["nivel"] == {"dibujos": "completa", "voz": "grande"} and "perfil" not in j
    assert j["motores"]["imagen"] is False and j["motores"]["voz"] is False


def test_entrega_las_pantallas(tmp_path):
    d = tmp_path / "dist"; (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text("<h1>hola</h1>", "utf-8"); (d / "assets" / "a.js").write_text("x=1", "utf-8")
    c = cliente_de_prueba(tmp_path, dist=d)
    assert "hola" in c.get("/").text and c.get("/assets/a.js").text == "x=1"


def test_sin_pantallas_compiladas_lo_explica(tmp_path):
    r = cliente_de_prueba(tmp_path, dist=tmp_path / "no-hay").get("/")
    assert r.status_code == 503 and "npm run build" in r.text
