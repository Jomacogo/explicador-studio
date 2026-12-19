"""ajustes.json lo escriben el programa y el instalador: no queda a medias, no se pisan y, si se daña, el programa abre igual."""
import json
import os
import subprocess
import sys
import textwrap

import pytest

from app import ajustes
from conftest import RAIZ, cfg_de_prueba, cliente_de_prueba
from motor import config, disco
from motores import comun
from motores.voz import instalar as ivoz

OCULTO = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


@pytest.mark.parametrize("queda", [b"", b"\0" * 40, b'{"motores": {"voz_mod', b"[]"])
def test_un_ajustes_danado_se_aparta_y_el_programa_abre(tmp_path, queda):
    cfg = cfg_de_prueba(tmp_path)
    config.cambiar(cfg, voz_modelo="pequena")
    (cfg.datos / "ajustes.json").write_bytes(queda)
    assert config.cargar(cfg.datos, cfg.programa).voz_modelo == "grande"   # lo de fábrica
    assert (cfg.datos / config.DANADO).read_bytes() == queda and not (cfg.datos / "ajustes.json").exists()
    r = cliente_de_prueba(tmp_path).get("/api/ajustes").json()
    assert any(config.DANADO in a for a in r["avisos"])


def test_un_corte_al_guardar_deja_los_ajustes_de_antes(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path)
    config.cambiar(cfg, voz_modelo="pequena")
    monkeypatch.setattr(disco.os, "replace", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        ajustes.guardar(cfg, area_canal="Historia")
    monkeypatch.undo()
    assert json.loads((cfg.datos / "ajustes.json").read_text("utf-8")) == {"motores": {"voz_modelo": "pequena"}}


def test_dos_programas_guardando_a_la_vez_no_se_pisan(tmp_path):
    """El instalador es otro proceso: cada uno cambia lo suyo 60 veces y no se pierde nada."""
    cfg = cfg_de_prueba(tmp_path)
    config.cambiar(cfg, hf_home=tmp_path / "mi_hf")
    codigo = textwrap.dedent(f"""
        import sys
        from pathlib import Path
        from motor import config
        cfg = config.cargar(Path({str(cfg.datos)!r}), Path({str(cfg.programa)!r}))
        print("listo", flush=True)
        for k in range(60):
            config.cambiar(cfg, vram_mb=8000 + k)
    """)
    p = subprocess.Popen([sys.executable, "-c", codigo], cwd=RAIZ, stdout=subprocess.PIPE, env={**os.environ, "PYTHONUTF8": "1"}, **OCULTO)
    p.stdout.readline()
    for k in range(60):
        assert ajustes.guardar(cfg, area_canal=f"tema {k}")["area_canal"] == f"tema {k}"
        assert config.cargar(cfg.datos, cfg.programa).hf_home == tmp_path / "mi_hf"
    assert p.wait(60) == 0
    d = json.loads((cfg.datos / "ajustes.json").read_text("utf-8"))
    assert d["area_canal"] == "tema 59" and d["motores"]["vram_mb"] == 8059 and d["motores"]["hf_home"] == str(tmp_path / "mi_hf")


def test_enlazar_la_voz_no_vuelve_a_encender_las_fotos(tmp_path, monkeypatch):
    cfg = cfg_de_prueba(tmp_path)
    instalador = config.cargar(cfg.datos, cfg.programa)

    def uv(*a, **k):
        if a[0] == "venv":
            py = comun.python_de_venv(a[-1]); py.parent.mkdir(parents=True, exist_ok=True); py.write_text("")
            config.cambiar(cfg, fotos_archivo=False)   # la persona las apaga mientras se instala
    monkeypatch.setattr(comun, "uv", uv)
    monkeypatch.setattr(ivoz.perfiles, "faltan_voz", lambda *a: [])
    ivoz.instalar(instalador, tmp_path / "mi_hf")
    ahora = config.cargar(cfg.datos, cfg.programa)
    assert ahora.fotos_archivo is False and ahora.hf_home == tmp_path / "mi_hf"


def test_renombrar_espera_a_quien_tenga_la_carpeta(tmp_path, monkeypatch):
    """Un antivirus la puede tener tomada unos segundos recién descomprimida."""
    (tmp_path / "a").mkdir()
    de_verdad, veces = os.replace, []

    def tomada(de, a):
        veces.append(1)
        if len(veces) < 3:
            raise PermissionError("en uso")
        de_verdad(de, a)
    monkeypatch.setattr(disco.os, "replace", tomada)
    disco.renombrar(tmp_path / "a", tmp_path / "b")
    assert (tmp_path / "b").is_dir() and len(veces) == 3
