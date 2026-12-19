"""Guion: pegarlo, revisarlo con las mismas comprobaciones del motor y cambiar textos de un plano.

Los cambios de texto pasan por ruamel.yaml en modo ida y vuelta: se conservan los comentarios (las
fuentes de las cifras), las comillas y el estilo `{t: …, im: …}` de cada plano.
"""
from __future__ import annotations

import io
import re
from pathlib import Path

import yaml
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq
from ruamel.yaml.scalarstring import DoubleQuotedScalarString, SingleQuotedScalarString
from ruamel.yaml.util import load_yaml_guess_indent

from app import proyectos
from app.proyectos import NoExiste
from motor import disco
from motor import estilo as mestilo
from motor import guion
from motores import perfiles


def _vacio(**kw) -> dict:
    return {"ok": False, "error": None, "avisos": [], "resumen": [], "planos": [], **kw}


def analizar(c: Path, tema: dict, cfg=None) -> dict:
    """Con `cfg`, los avisos también siguen los ajustes de la persona (fotos apagadas, tope de dibujos)."""
    if not (c / "guion.yaml").exists():
        return _vacio()
    try:
        g, avisos = guion.armar(c, tema, **(perfiles.limites(cfg) if cfg is not None else {}), solo_short=guion.es_solo_short(c))
    except guion.Mal as e:
        return _vacio(error=str(e))
    except yaml.YAMLError as e:
        marca = getattr(e, "problem_mark", None)
        donde = f" (línea {marca.line + 1})" if marca else ""
        return _vacio(error=f"El guion no se puede leer{donde}: {getattr(e, 'problem', None) or e}")
    except (KeyError, TypeError, AttributeError, ValueError) as e:
        return _vacio(error=f"El guion no tiene la forma esperada ({type(e).__name__}: {e}).")
    planos = [{"bloque": b, "n": k, "t": p["t"], "plano": p.get("plano", "escena"), "dibujos": list(p.get("_dibujos", []))}
              for b, es in [("largo", g["escenas"])] + [(f"short{i}", s["escenas"]) for i, s in enumerate(g.get("shorts", []), 1)]
              for k, p in enumerate(es, 1)]
    return {"ok": True, "error": None, "avisos": avisos, "resumen": guion.resumen(g), "planos": planos}


def guardar_yaml(c: Path, texto: str, tema: dict, cfg=None) -> dict:
    disco.escribir(c / "guion.yaml", texto.replace("\r\n", "\n"))
    return analizar(c, tema, cfg)


def _sangria_mapas(texto: str) -> int:
    """La sangría de las claves anidadas (la menor de las líneas sangradas que no son «- » ni comentario)."""
    sangrias = [len(l) - len(l.lstrip(" ")) for l in texto.splitlines()
                if l.startswith(" ") and l.strip() and l.lstrip()[0] not in "-#"]
    return min(sangrias, default=2)


def _yaml(texto: str) -> YAML:
    y = YAML()
    y.preserve_quotes = True
    y.width = 4096
    try:
        _, ind, bsi = load_yaml_guess_indent(texto)
    except Exception:  # sin pistas: listas como las de los guiones de ejemplo
        ind, bsi = 4, 2
    y.indent(mapping=_sangria_mapas(texto), sequence=ind or 2, offset=bsi or 0)
    return y


def cambiar_texto(c: Path, bloque: str, n: int, texto: str) -> None:
    f = c / "guion.yaml"
    original = f.read_text("utf-8")
    y = _yaml(original)
    d = y.load(original)
    donde = "del largo" if bloque == "largo" else f"del short {bloque.removeprefix('short')}"
    try:
        if bloque == "largo":
            planos = d["largo"]
        elif m := re.fullmatch(r"short(\d+)", bloque):
            planos = d["shorts"][int(m[1]) - 1]["planos"]
        else:
            raise KeyError(bloque)
        if n < 1:
            raise IndexError(n)
        p = planos[n - 1]
        viejo = p["t"]
    except (KeyError, IndexError, TypeError):
        raise NoExiste(f"No existe el plano {n} {donde}.") from None
    if isinstance(viejo, DoubleQuotedScalarString):
        texto = DoubleQuotedScalarString(texto)
    elif isinstance(viejo, SingleQuotedScalarString):
        texto = SingleQuotedScalarString(texto)
    p["t"] = texto
    sal = io.StringIO()
    y.dump(d, sal)
    disco.escribir(f, sal.getvalue())


def solo_el_short(texto: str) -> str:
    """Un guion de ejemplo recortado a su primer short, para quien hace solo un short."""
    y = _yaml(texto)
    d = y.load(texto)
    for k in ("titulo", "descripcion", "miniatura", "largo"):
        d.pop(k, None)
    s = d["shorts"][0]
    del d["shorts"][1:]
    s.pop("refiere_largo", None)
    s["descripcion"] = " ".join(x for x in str(s["descripcion"]).splitlines() if "{LARGO}" not in x).strip()
    usa = {n for p in s["planos"] for n in guion.imagenes(p)}
    for n in [n for n in d["dibujos"] if n not in usa]:
        del d["dibujos"][n]
    sal = io.StringIO()
    y.dump(d, sal)
    return sal.getvalue()


def _usa(shorts: list) -> set[str]:
    """Los dibujos que salen en esos shorts (los planos a medio escribir cuentan como vacíos)."""
    return {n for s in shorts if isinstance(s, dict) for n in guion.imagenes(s.get("planos") or [])}


def _lista(d: dict, k: str) -> list:
    return d[k] if isinstance(d.get(k), list) else []


def _mapa(d: dict, k: str) -> dict:
    return d[k] if isinstance(d.get(k), dict) else {}


def _es_el_mismo(a, b) -> bool:
    """¿`b` es el short `a` con retoques? El mismo título o al menos la mitad de sus frases."""
    if not isinstance(a, dict) or not isinstance(b, dict):
        return False
    frases = [{p.get("t") for p in s.get("planos") or [] if isinstance(p, dict)} for s in (a, b)]
    return a.get("titulo") == b.get("titulo") or 2 * len(frases[0] & frases[1]) >= max(1, len(frases[0]))


def _nuevos(viejos: list, todos: list) -> list[int]:
    """Los puestos de `todos` que no son ninguno de los `viejos` (ni uno de ellos retocado)."""
    libres, retocados = list(range(len(todos))), []
    for v in viejos:
        i = next((i for i in libres if todos[i] == v), None)
        retocados.append(v) if i is None else libres.remove(i)
    for v in retocados:
        if (i := next((i for i in libres if _es_el_mismo(v, todos[i])), None)) is not None:
            libres.remove(i)
    return libres


def solo_lo_nuevo(original: str, ahora: str, cuantos: int) -> tuple[str, int, bool]:
    """Al sacar shorts Claude solo puede agregar: hasta `cuantos` shorts al final (quedan con `despues: true`) y los
    dibujos y personajes que no existían. Devuelve (el guion así, cuántos shorts nuevos hay, ¿había tocado algo más?)."""
    o, a = yaml.safe_load(original), yaml.safe_load(ahora)
    if not isinstance(a, dict):
        raise ValueError("guion.yaml no es un guion")
    viejos, todos = _lista(o, "shorts"), _lista(a, "shorts")
    nuevos = _nuevos(viejos, todos)
    secciones = ("shorts", "dibujos", "personajes")
    toco = ({k: v for k, v in a.items() if k not in secciones} != {k: v for k, v in o.items() if k not in secciones}
            or [s for i, s in enumerate(todos) if i not in nuevos] != viejos
            or any(i < len(viejos) for i in nuevos)
            or any(_mapa(a, sec).get(k) != v for sec in secciones[1:] for k, v in _mapa(o, sec).items()))
    y = _yaml(ahora)
    n = y.load(ahora)
    if not toco and len(nuevos) <= cuantos:   # solo agregó: se queda con su texto y sus comentarios (las fuentes)
        if all(todos[i].get("despues") is True for i in nuevos if isinstance(todos[i], dict)):
            return ahora, len(nuevos), False
        for i in nuevos:
            if isinstance(n["shorts"][i], dict):
                n["shorts"][i]["despues"] = True
        return _volcar(y, n), len(nuevos), False
    y = _yaml(original)
    d = y.load(original)
    nuevos = nuevos[:cuantos]
    if not viejos and nuevos:
        d["shorts"] = CommentedSeq()
    for i in nuevos:
        if isinstance(n["shorts"][i], dict):
            n["shorts"][i]["despues"] = True
        d["shorts"].append(n["shorts"][i])
    usa = _usa([todos[i] for i in nuevos])
    for sec in secciones[1:]:
        for k in _mapa(a, sec):
            if k not in _mapa(o, sec) and (sec == "personajes" or k in usa):
                if not isinstance(d.get(sec), dict):
                    d[sec] = CommentedMap()
                d[sec][k] = n[sec][k]
    return _volcar(y, d), len(nuevos), toco


def sin_shorts_desde(texto: str, antes: int) -> str:
    """El guion sin los shorts que van después de los primeros `antes`, ni los dibujos que solo usan ellos."""
    y = _yaml(texto)
    d = y.load(texto)
    fuera = _lista(d, "shorts")[antes:]
    if not fuera:
        return texto
    quedan = _usa([{"planos": d.get("largo")}, *d["shorts"][:antes]])
    for k in _usa(fuera) - quedan:
        _mapa(d, "dibujos").pop(k, None)
    del d["shorts"][antes:]
    return _volcar(y, d)


def _volcar(y: YAML, d) -> str:
    sal = io.StringIO()
    y.dump(d, sal)
    return sal.getvalue()


def dibujos_def(c: Path) -> dict:
    """La sección «dibujos:» de guion.yaml tal como está ({} si no se puede leer)."""
    try:
        d = yaml.safe_load((c / "guion.yaml").read_text("utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    dib = d.get("dibujos") if isinstance(d, dict) else None
    return dib if isinstance(dib, dict) else {}


def poner_dibujo(c: Path, nombre: str, definicion: dict) -> None:
    """Deja la definición de un dibujo como `definicion`, conservando el formato del resto de guion.yaml."""
    f = c / "guion.yaml"
    original = f.read_text("utf-8")
    y = _yaml(original)
    d = y.load(original)
    actual = d["dibujos"][nombre]
    if hasattr(actual, "clear"):   # se queda con su estilo (en línea o en bloque)
        actual.clear()
        actual.update(definicion)
    else:
        d["dibujos"][nombre] = definicion
    sal = io.StringIO()
    y.dump(d, sal)
    disco.escribir(f, sal.getvalue())


# --- rutas ---------------------------------------------------------------------------------------

router = APIRouter()


class Texto(BaseModel):
    yaml: str


class Plano(BaseModel):
    bloque: str
    n: int
    texto: str


def _claude_en(request: Request, id: str, tipos: tuple[str, ...]):
    """Un 409 si Claude está con el guion de este video: lo que se escribiera ahora se perdería."""
    t = request.app.state.cola.de_proyecto(id)
    if t is not None and t.tipo in tipos and t.estado in ("en_cola", "corriendo"):
        return JSONResponse({"mensaje": "Claude está trabajando en el guion de este video. Espera a que termine o cancela el trabajo."}, 409)


def _tema(cfg, id: str) -> dict:
    p = proyectos.leer(cfg, id)
    if not p.get("estilo"):
        raise NoExiste("Este video no tiene estilo; créalo desde Crear video.")
    tema = mestilo.leer_tema(proyectos._estilo_dir(cfg, p["estilo"]))
    palabras = (p.get("opciones") or {}).get("palabras") if isinstance(p.get("opciones"), dict) else None
    return {**tema, "palabras_largo": palabras} if palabras else tema


@router.get("/api/proyectos/{id}/guion")
def ver(request: Request, id: str):
    cfg = request.app.state.cfg
    c = proyectos.carpeta(cfg, id)
    f = c / "guion.yaml"
    return {"yaml": f.read_text("utf-8") if f.exists() else "", **analizar(c, _tema(cfg, id), cfg)}


@router.put("/api/proyectos/{id}/guion")
def pegar(request: Request, id: str, datos: Texto):
    if no := _claude_en(request, id, ("auto", "cambio", "sacar_shorts")):
        return no
    cfg = request.app.state.cfg
    return guardar_yaml(proyectos.carpeta(cfg, id), datos.yaml, _tema(cfg, id), cfg)


@router.patch("/api/proyectos/{id}/guion/plano")
def cambiar(request: Request, id: str, datos: Plano):
    cfg = request.app.state.cfg
    c = proyectos.carpeta(cfg, id)
    if not datos.texto.strip():
        return JSONResponse({"mensaje": "Escribe el texto del plano."}, 422)
    if not (c / "guion.yaml").exists():
        raise NoExiste("Este video todavía no tiene guion.")
    if no := _claude_en(request, id, ("sacar_shorts",)):   # mientras saca shorts, lo demás vuelve a como estaba
        return no
    cambiar_texto(c, datos.bloque, datos.n, datos.texto.strip())
    proyectos.marcar_a_mano(cfg, id, planos=[{"bloque": datos.bloque, "n": datos.n, "t": datos.texto.strip()}])
    return analizar(c, _tema(cfg, id), cfg)
