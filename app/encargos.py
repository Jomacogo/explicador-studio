"""Encargos para Claude: qué se le pide en cada paso, qué se le deja en `trabajo/claude/` y cómo se revisa lo que
responde. Claude solo recibe rutas relativas a la carpeta del video."""
from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from app import proyectos
from motor import estilo as mestilo
from motor.config import Config
from motores import perfiles

RAIZ = Path(__file__).resolve().parent.parent
INSTRUCCIONES = RAIZ / "instrucciones"
NOMBRES = ("tema", "guion", "corregir", "elegir_dibujos", "revisar", "miniatura", "cambio", "sacar_shorts")
# Qué archivos de instrucciones lleva cada encargo, además de comun.md.
PIEZAS = {"tema": ["tema"], "guion": ["guion"], "corregir": ["guion"], "elegir_dibujos": ["dibujos"],
          "revisar": ["guion", "revisar"], "miniatura": ["miniatura"], "cambio": ["guion", "cambio"],
          "sacar_shorts": ["guion", "sacar_shorts"]}


def _objeto(**props) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


_TEXTO = {"type": "string"}
_PLANOS = {"type": "array", "items": {"type": "string", "pattern": r"^(largo|short\d+):\d+$"}}
ESQUEMAS: dict[str, dict | None] = {
    "tema": _objeto(tema=_TEXTO, pregunta=_TEXTO, por_que=_TEXTO),
    "guion": None,
    "corregir": None,
    "elegir_dibujos": _objeto(elegidos={"type": "object", "additionalProperties": {"type": "integer"}},
                              rehacer={"type": "array", "items": _TEXTO},
                              motivos={"type": "object", "additionalProperties": _TEXTO}),
    "revisar": _objeto(planos_cambiados=_PLANOS, resumen=_TEXTO),
    "miniatura": _objeto(elegida=_TEXTO, por_que=_TEXTO),
    "cambio": _objeto(planos_cambiados=_PLANOS, resumen=_TEXTO),
    "sacar_shorts": _objeto(resumen=_TEXTO),
}


@dataclass
class Encargo:
    nombre: str
    pedido: str
    instrucciones: Path
    esquema: dict | None


def _dir(c: Path) -> Path:
    d = c / "trabajo" / "claude"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _escribir(f: Path, datos) -> None:
    texto = datos if isinstance(datos, str) else json.dumps(datos, ensure_ascii=False, indent=1)
    f.write_text(texto, "utf-8", newline="\n")


def _rel(c: Path, f: Path) -> str:
    return f.relative_to(c).as_posix()


def _fijos(p: dict) -> dict:
    m = proyectos.a_mano(p)
    return {"dibujos": m["dibujos"], "planos": m["planos"]}


def ya_hechos(cfg: Config) -> list[str]:
    """Títulos y temas de los videos que ya hay, para no repetir tema."""
    from app import biblioteca
    vistos: list[str] = []
    for x in biblioteca.lista(cfg, None):
        vistos.append(str(x.get("titulo") or ""))
    base = proyectos.videos(cfg)
    if base.is_dir():
        for c in sorted(base.iterdir()):
            p = proyectos._json(c / "proyecto.json") if c.is_dir() else None
            if isinstance(p, dict):
                vistos.append(str(p.get("tema") or ""))
    sal: list[str] = []
    for v in (v.strip() for v in vistos):
        if v and v not in sal:
            sal.append(v)
    return sal


def _opciones(cfg: Config, p: dict) -> tuple[list[int], int]:
    o = p.get("opciones") if isinstance(p.get("opciones"), dict) else {}
    palabras = o.get("palabras") or proyectos.palabras_de(cfg, p.get("estilo") or "", "medio")
    return list(palabras), int(o.get("shorts", 2))


def _pedido(cfg: Config, c: Path, p: dict, nombre: str, d: Path, datos: dict) -> list[str]:
    estilo = p.get("estilo") or ""
    area = (p.get("area") or "").strip()
    if nombre == "tema":
        _escribir(d / "ya_hechos.txt", "\n".join(ya_hechos(cfg)) + "\n")
        return [f"Área del canal: {area or 'libre (elige un tema que interese a mucha gente)'}",
                f"Estilo: {estilo}",
                "Lo que ya tiene la persona (no lo repitas): trabajo/claude/ya_hechos.txt",
                "Elige un tema y responde con el JSON del encargo."]
    if nombre == "guion":
        tema = mestilo.leer_tema(proyectos._estilo_dir(cfg, estilo))
        ejemplo = proyectos._estilo_dir(cfg, estilo) / "ejemplo" / "guion.yaml"
        if ejemplo.exists():
            shutil.copy(ejemplo, d / "ejemplo.yaml")
        palabras, shorts = _opciones(cfg, p)
        formato = [] if proyectos.es_short(p) else [
            f"Largo: entre {palabras[0]} y {palabras[1]} palabras de narración.",
            {0: "Shorts: ninguno (no escribas «shorts»).", 1: "Shorts: 1 short."}.get(shorts, f"Shorts: {shorts} shorts.")]
        lineas = [f"Tema: {p.get('tema') or ''}"]
        if p.get("pregunta"):
            lineas.append(f"Pregunta de misterio: {p['pregunta']}")
        lineas += [f"Área del canal: {area or 'libre'}",
                   f"Estilo: {estilo} (guion de ejemplo: trabajo/claude/ejemplo.yaml)",
                   f"Fondos de este estilo: {', '.join(tema.get('fondos', {}))}",
                   *formato,
                   "Escribe guion.yaml en esta carpeta, con todo lo que piden las instrucciones."]
        return lineas
    if nombre == "corregir":
        avisos = datos.get("avisos") or []
        _escribir(d / "avisos.txt", "\n".join(avisos if isinstance(avisos, list) else [str(avisos)]) + "\n")
        lineas = ["guion.yaml tiene estos avisos o errores: trabajo/claude/avisos.txt",
                  "Corrígelos en guion.yaml tocando lo mínimo."]
        for f in datos.get("mantener") or []:
            lineas.append(f"Deja este texto tal cual en el plano {f['n']} ({f['bloque']}): {f['t']}")
        return lineas
    if nombre == "elegir_dibujos":
        _escribir(d / "candidatos.json", datos.get("candidatos") or {})
        _escribir(d / "fijos.json", _fijos(p))
        hojas = sorted((c / "trabajo" / "dibujos").glob("hoja_*.jpg"), key=lambda f: int(f.stem.split("_")[1]))
        return (["Candidatos por dibujo: trabajo/claude/candidatos.json",
                 "Elegidos a mano (no los toques): trabajo/claude/fijos.json",
                 "Hojas de contactos:"] + [f"- {_rel(c, h)}" for h in hojas]
                + ["Si un candidato no sale en las hojas, su imagen está en trabajo/dibujos/crudo/<nombre>_<semilla>_*.png.",
                   "Elige y responde con el JSON del encargo."])
    if nombre == "revisar":
        _escribir(d / "cambiados.json", datos.get("cambiados") or [])
        _escribir(d / "fijos.json", _fijos(p))
        hojas = sorted(c.glob("trabajo/revision_*.jpg")) + sorted(c.glob("trabajo/short*/revision_*.jpg"))
        return (["Planos a mirar: trabajo/claude/cambiados.json",
                 "Textos escritos a mano (no los cambies): trabajo/claude/fijos.json",
                 "Hojas de capturas:"] + [f"- {_rel(c, h)}" for h in hojas]
                + ["Arregla en guion.yaml lo que no funcione y responde con el JSON del encargo."])
    if nombre == "miniatura":
        from app import revision
        return (["Variantes de la miniatura:"] + [f"- {m['archivo']}" for m in revision.miniaturas(cfg, p["id"])]
                + ["Elige una y responde con el JSON del encargo."])
    if nombre == "cambio":
        texto = str(datos.get("pedido") or "").strip()
        _escribir(d / "pedido.txt", texto + "\n")
        lineas = [f"Pedido: {texto}"]
        if datos.get("bloque") and datos.get("n"):
            lineas.append(f"Plano: {datos['bloque']} {datos['n']}")
        return lineas + ["Haz el cambio en guion.yaml y responde con el JSON del encargo."]
    if nombre == "sacar_shorts":
        from app import guiones
        n = int(datos["cuantos"])
        hojas = sorted((c / "trabajo").glob("revision_*.jpg"), key=lambda f: int(f.stem.split("_")[1]))
        tope = perfiles.limites(cfg)["tope_dibujos"]
        caben = max(0, min(4 * n, tope - len(guiones.dibujos_def(c)))) if tope else 4 * n
        return [f"Saca {n} {'short nuevo' if n == 1 else 'shorts nuevos'} de este video.",
                "Lee guion.yaml (el largo) y mira sus hojas de capturas:", *[f"- {_rel(c, h)}" for h in hojas],
                "Agrégalos al final de «shorts» en guion.yaml.",
                "No cambies «largo», los shorts que ya hay ni los dibujos que ya existen.",
                f"Puedes agregar como mucho {caben} {'dibujo nuevo' if caben == 1 else 'dibujos nuevos'}." if caben
                else "No agregues dibujos nuevos: usa los que ya hay.",
                "Responde con el JSON del encargo."]
    raise ValueError(f"encargo «{nombre}» desconocido")


FORMATO_SHORT = "Formato: solo un short vertical de 40-55 s (80-130 palabras). No escribas «largo» ni «miniatura»."


def _limites(cfg: Config, p: dict, dibujos: bool = True) -> list[str]:
    """Lo que Claude tiene que respetar siempre que toca el guion: si es solo un short y lo que la persona apagó o
    acotó en Ajustes."""
    lim = perfiles.limites(cfg)
    return ([FORMATO_SHORT] if proyectos.es_short(p) else []) + (["Fotos de archivo: no uses planos «archivo» (están apagadas)."] if not lim["fotos"] else []) + (
        [f"Dibujos nuevos: como mucho {lim['tope_dibujos']}."] if lim["tope_dibujos"] and dibujos else [])


def preparar(cfg: Config, c: Path, p: dict, nombre: str, **datos) -> Encargo:
    """Deja en `c/trabajo/claude/` las instrucciones y lo que el encargo lee, y arma el pedido."""
    if nombre not in NOMBRES:
        raise ValueError(f"encargo «{nombre}» desconocido")
    d = _dir(c)
    instr = d / f"instrucciones_{nombre}.md"
    piezas = ["comun", *PIEZAS[nombre]]
    _escribir(instr, "\n\n".join((INSTRUCCIONES / f"{x}.md").read_text("utf-8").strip() for x in piezas) + "\n")
    pedido = "\n".join([f"Encargo: {nombre}", *_pedido(cfg, c, p, nombre, d, datos),
                        *(_limites(cfg, p, dibujos=nombre != "sacar_shorts")   # ese encargo ya dice cuántos caben
                          if nombre in ("guion", "corregir", "revisar", "cambio", "sacar_shorts") else [])]) + "\n"
    return Encargo(nombre, pedido, instr, ESQUEMAS[nombre])


# --- revisar lo que responde Claude ---------------------------------------------------------------

def _bloques(g: dict) -> list[tuple[str, list]]:
    """Los planos de cada bloque; lo que no es un plano (un texto suelto que escribió Claude) cuenta como vacío."""
    def planos(es) -> list[dict]:
        return [e if isinstance(e, dict) else {} for e in es] if isinstance(es, list) else []
    shorts = g.get("shorts") if isinstance(g.get("shorts"), list) else []
    return [("largo", planos(g.get("escenas")))] + [
        (f"short{i}", planos(s.get("escenas") if isinstance(s, dict) else None)) for i, s in enumerate(shorts, 1)]


def huellas_planos(g: dict) -> dict[str, str]:
    """`"largo:3"` → huella de lo que se ve y se oye en ese plano (texto, plantilla, dibujos y sus campos)."""
    sal = {}
    defs = g.get("dibujos") if isinstance(g.get("dibujos"), dict) else {}
    for b, es in _bloques(g):
        for k, e in enumerate(es, 1):
            visible = {x: v for x, v in e.items() if not x.startswith("_") and x != "fondo"}
            visible["_dibujos"] = e.get("_dibujos") or []
            visible["_defs"] = {n: defs.get(n) for n in visible["_dibujos"]}   # un prompt nuevo también cambia el plano
            sal[f"{b}:{k}"] = hashlib.sha1(json.dumps(visible, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    return sal


def cambiados(c: Path, g: dict) -> list[str]:
    f = c / "trabajo" / "claude" / "revisado.json"
    viejo = proyectos._json(f) if f.exists() else None
    viejo = viejo if isinstance(viejo, dict) else {}
    return [k for k, h in huellas_planos(g).items() if viejo.get(k) != h]


def guardar_revisado(c: Path, g: dict) -> None:
    _escribir(_dir(c) / "revisado.json", huellas_planos(g))


def validar_eleccion(datos, candidatos: dict[str, list[int]], fijos: set[str]) -> tuple[dict[str, int], list[str], dict[str, str]]:
    """Lo que sirve de la respuesta de Claude: nombres y semillas que existen, nunca los fijos."""
    if not isinstance(datos, dict):
        return {}, [], {}
    validos = {n for n in candidatos if n not in fijos}
    rehacer: list[str] = []
    for n in datos.get("rehacer") or [] if isinstance(datos.get("rehacer"), list) else []:
        if isinstance(n, str) and n in validos and n not in rehacer:
            rehacer.append(n)
    elegidos = {}
    el = datos.get("elegidos") if isinstance(datos.get("elegidos"), dict) else {}
    for n, s in el.items():
        if n in validos and n not in rehacer and isinstance(s, int) and not isinstance(s, bool) and s in candidatos[n]:
            elegidos[n] = s
    mot = datos.get("motivos") if isinstance(datos.get("motivos"), dict) else {}
    motivos = {n: str(m) for n, m in mot.items() if (n in elegidos or n in rehacer) and str(m).strip()}
    return elegidos, rehacer, motivos


def validar_miniatura(datos, archivos: list[str]) -> str | None:
    e = datos.get("elegida") if isinstance(datos, dict) else None
    return e if isinstance(e, str) and e in archivos else None


def textos_fijos_perdidos(g: dict, fijos: list[dict]) -> list[dict]:
    """Los textos escritos a mano que ya no están en su bloque."""
    bloques = dict(_bloques(g))
    return [f for f in fijos if f.get("t") not in [e.get("t") for e in bloques.get(f.get("bloque"), [])]]
