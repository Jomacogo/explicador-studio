"""guion.yaml -> guion.json, con todas las comprobaciones que se pueden hacer antes de gastar tiempo de GPU.

armar() devuelve el guion y la lista de avisos; los errores que impiden seguir salen como Mal, nombrando el plano.
"""
import json
import re
import time
import unicodedata
from pathlib import Path

import yaml

PLANTILLAS = {  # plantilla: campos obligatorios
    "escena": ["im"], "versus": ["izq", "der"], "retrato": ["im"], "idea": ["im"], "medida": ["im", "metros", "cifra"], "cuenta": ["a"],
    "fichas": ["fichas"], "mapa": ["centro", "ancho"], "linea": ["desde", "hasta", "eventos"], "balanza": ["izq", "der"], "archivo": ["archivo"],
    "cita": ["cita"], "suma": ["piezas"], "barras": ["barras"], "lista": ["puntos"], "libre": []}
CON_NARRADOR = {"idea": "narrador/piensa", "linea": "narrador/senala", "balanza": "narrador/duda", "lista": "narrador/senala"}
EN_FRASE = {"en", "hasta", "tachar", "marcar", "temblor", "pregunta"}  # campos cuyo valor es una frase de la narración (en «hasta», solo dentro de zonas)
PROHIBIDOS_FINAL = ("suscr", "video completo", "historia completa", "guarda este", "en el canal")
# Misterio: se da a entender que falta algo, NUNCA se pide esperar. Frases vetadas en narración, títulos y gancho.
PIDE_ESPERAR = ("espera", "esperes", "esperen", "esperate", "quedate", "quedense", "hasta el final", "al final te", "al final del video",
                "te lo cuento", "te lo digo", "te lo dire", "te lo explico", "no te vayas", "no te muevas", "sigue viendo",
                "no dejes de ver", "mira hasta", "no cambies", "mas adelante te", "ya lo veras")
MISTERIO = ("abre", "recuerda", "responde")


class Mal(ValueError):
    """Error del guion que impide seguir; el mensaje dice qué plano y qué arreglar."""


SOLO_SHORT = "Este video es solo un short: el guion lleva un solo short y no lleva «largo»."


def es_short(p) -> bool:
    """¿Este video (lo que dice su proyecto.json) es solo un short?"""
    o = p.get("opciones") if isinstance(p, dict) else None
    return isinstance(o, dict) and o.get("tipo") == "short"


def es_solo_short(carpeta) -> bool:
    """Lo mismo, leyendo `proyecto.json`. Windows lo niega un instante mientras la aplicación lo guarda: se reintenta."""
    f = Path(carpeta) / "proyecto.json"
    for _ in range(40):
        try:
            return es_short(json.loads(f.read_text(encoding="utf-8")))
        except PermissionError:
            time.sleep(0.05)
        except (OSError, ValueError):
            return False
    raise Mal("No se pudo leer proyecto.json: otro programa lo tiene abierto. Prueba otra vez.")


def norm(s):
    s = "".join(c for c in unicodedata.normalize("NFD", str(s).lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9 ]", "", s).split()


def _esta(frase, texto):
    f, t = norm(frase), norm(texto)
    return bool(f) and any(t[i:i + len(f)] == f for i in range(len(t) - len(f) + 1))


def frases(nodo, clave=None, padre=None):
    """Todas las frases de la narración a las que se engancha algo: «texto @frase» y los campos «en», «tachar»…"""
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            if k not in ("t", "nota", "archivo", "recorte") and not k.startswith("_"):
                yield from frases(v, k, nodo)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from frases(v, clave, padre)
    elif isinstance(nodo, str):
        m = re.search(r"@([^@]+)$", nodo)
        if m:
            yield m[1].strip()
        elif clave in EN_FRASE:
            yield nodo


def imagenes(nodo):
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            if k in ("im", "quien", "detras") and isinstance(v, str):
                yield v
            else:
                yield from imagenes(v)
    elif isinstance(nodo, list):
        for v in nodo:
            yield from imagenes(v)


def _plano(p, donde, tema, g, previo, vertical):
    if not isinstance(p, dict) or not p.get("t"):
        raise Mal(f"{donde}: falta «t» (la narración)")
    p["t"] = " ".join(str(p["t"]).split())
    if re.search(r"\d", p["t"]):
        raise Mal(f"{donde}: los números de la narración van con letras: {p['t'][:70]}")
    pl = p.setdefault("plano", "escena")
    if pl not in PLANTILLAS:
        raise Mal(f"{donde}: plantilla «{pl}» desconocida; hay {', '.join(PLANTILLAS)}")
    falta = [c for c in PLANTILLAS[pl] if c not in p]
    if falta:
        raise Mal(f"{donde} ({pl}): falta {', '.join(falta)}")
    if pl == "idea":
        p.setdefault("quien", CON_NARRADOR["idea"])
    elif p.get("quien") is True:
        p["quien"] = CON_NARRADOR.get(pl, "narrador/explica")
    for f in frases(p):
        if not _esta(f, p["t"]):
            raise Mal(f"{donde}: «@{f}» no se dice en «{p['t']}»")
    usa = list(dict.fromkeys(imagenes(p)))
    for n in usa:
        if not n.startswith("narrador/") and n not in g["dibujos"]:
            raise Mal(f"{donde}: el dibujo «{n}» no está en «dibujos»")
    if not p.get("fondo"):  # el del dibujo principal; si no tiene, el siguiente de la rotación que no repita
        f = next((g["dibujos"][n].get("fondo") for n in usa if n in g["dibujos"]), None)
        rot = tema["rotacion"]
        p["fondo"] = f or next(c for k in range(len(rot)) if (c := rot[(donde[2] + k) % len(rot)]) != previo)
    if p["fondo"] not in tema["fondos"]:
        raise Mal(f"{donde}: fondo «{p['fondo']}» desconocido; hay {', '.join(tema['fondos'])}")
    for n in usa:
        if n in g["dibujos"]:
            g["dibujos"][n].setdefault("fondo", p["fondo"])
            if g["dibujos"][n]["tipo"] == "escena":
                g["formas"].setdefault(n, set()).add("v" if vertical else "h")
    p["_dibujos"] = usa
    return p["fondo"]


def _textos(e):
    """Lo que se oye o se lee en un plano: narración y títulos."""
    t = [e["t"]]
    for c in ("titulo", "titulo_abajo", "dice"):
        v = e.get(c)
        t += v if isinstance(v, list) else [v] if isinstance(v, str) else []
    return " ".join(t)


def pide_esperar(es, extra=""):
    """Frases que piden esperar o quedarse (vetadas): [(plano, frase)]."""
    sal = []
    for k, txt in [(0, extra)] + [(k, _textos(e)) for k, e in enumerate(es, 1)]:
        sal += [(k, f) for f in PIDE_ESPERAR if _esta(f, txt)]
    return sal


def revisar_misterio(es, corto):
    """Una pregunta concreta se abre al principio y se responde al final, sin decir nunca que hay que esperar."""
    av, marcas = [], [e.get("misterio") for e in es]
    malos = [str(k) for k, m in enumerate(marcas, 1) if m and m not in MISTERIO]
    if malos:
        av.append(f"«misterio» solo puede ser {', '.join(MISTERIO)} (planos {', '.join(malos)})")
    ab = [k for k, m in enumerate(marcas) if m == "abre"]
    rs = [k for k, m in enumerate(marcas) if m == "responde"]
    rc = [k for k, m in enumerate(marcas) if m == "recuerda"]
    if not ab or not rs:
        return av + ["falta el misterio: un plano con «misterio: abre» al principio y otro con «misterio: responde» al final"]
    if len(ab) > 1 or len(rs) > 1:
        av.append("el misterio lleva un solo «abre» y un solo «responde»")
    ab, rs = ab[0], rs[-1]
    pal = [len(e["t"].split()) for e in es]
    total, hasta = sum(pal), lambda k: sum(pal[:k + 1])
    limite = 8 if corto else 35
    if hasta(ab) / 2.42 > limite:
        av.append(f"el misterio se abre a los ~{hasta(ab) / 2.42:.0f} s; debe quedar planteado antes de los {limite} s")
    if rs <= ab:
        av.append("la respuesta llega antes de la pregunta")
    if not corto:
        if (hasta(rs) - pal[rs]) / total < 0.8:
            av.append(f"la respuesta llega al {(hasta(rs) - pal[rs]) / total:.0%} del video; va en el último 20 %")
        if len([k for k in rc if ab < k < rs]) < 2:
            av.append("recuerda el misterio al menos 2 veces en el medio («misterio: recuerda»), sin pedir que esperen")
        if "?" not in _textos(es[ab])[len(es[ab]["t"]):]:
            av.append("el plano que abre el misterio debe mostrar la pregunta en pantalla («titulo» con ?)")
    return av


def revisar_short(i, s, g, solo: bool = False):
    """`solo`: el video es únicamente este short, así que no hay un largo al que invitar."""
    av, es = [], s["escenas"]
    pal = sum(len(e["t"].split()) for e in es)
    todo = " ".join(e["t"] for e in es)
    fr = [f.strip() for f in re.split(r"(?<=[.!?…])\s+", todo) if f.strip()]
    if not 14 <= len(es) <= 24:
        av.append(f"{len(es)} planos; deben ser 14-24 (uno cada 2-2,5 s)")
    if not 80 <= pal <= 130:
        av.append(f"{pal} palabras; deben ser 80-130 (40-55 s)")
    if not 9 <= len(fr[0].split()) <= 20:
        av.append(f"la 1.ª frase tiene {len(fr[0].split())} palabras; debe contar TODO el contraste (9-20)")
    if len(es[0]["t"].split()) > 7:
        av.append(f"el 1.er plano tiene {len(es[0]['t'].split())} palabras; va ≤ 7 (≤ 2 s) y la frase sigue en el 2.º")
    if fr[0].lower().startswith(("hay una", "¿sabías", "sabías")):
        av.append("el gancho abre con una frase abstracta")
    if len(fr) > 1 and (fr[1].lower().startswith(("se llamaba", "su nombre", "era el año", "en el año", "estamos en")) or len(fr[1].split()) <= 4):
        av.append("la 2.ª frase solo da nombre, fecha o lugar; debe subir la tensión")
    if any(x in fr[-1].lower() for x in PROHIBIDOS_FINAL):
        av.append("la última frase pide suscribirse o ver el video; debe ser el bucle con la primera")
    av += revisar_misterio(es, corto=True)  # la respuesta ocupa el lugar de la pregunta para comentar
    rs = [e for e in es if e.get("misterio") == "responde"]
    if rs and len(fr) > 1 and not (_esta(rs[-1]["t"], fr[-2]) or _esta(fr[-2], rs[-1]["t"])):
        av.append("la respuesta del misterio debe ser la penúltima frase (justo antes del bucle con la primera)")
    if "?" not in s.get("descripcion", ""):
        av.append("la pregunta para comentar va en la descripción")
    for k, f in pide_esperar(es, s.get("gancho", "")):
        av.append(f"pide esperar («{f}», plano {k}): se da a entender, nunca se dice")
    if not s.get("gancho"):
        av.append("falta «gancho» (texto del primer fotograma)")
    elif len(s["gancho"].split()) > 5:
        av.append("«gancho» pasa de 5 palabras")
    habla = "{LARGO}" in s.get("descripcion", "")
    if solo:
        if habla or s.get("refiere_largo"):
            av.append("es solo un short; no puede invitar a ver un largo")
    elif habla and not s.get("despues") and s.get("publicar_en") != g.get("publicar_en"):   # «despues»: se sacó más tarde
        av.append("habla del largo pero no se publica a la misma hora")
    elif s.get("refiere_largo") and not habla:
        av.append("falta {LARGO} en la descripción")
    return [f"short {i}: {a}" for a in av]


def revisar_largo(g, tema):
    av, es = [], g["escenas"]
    pal = sum(len(e["t"].split()) for e in es)
    a, b = tema.get("palabras_largo", [720, 1100])
    if not a <= pal <= b:
        av.append(f"{pal} palabras (~{pal / 145:.1f} min); la meta es {a}-{b}")
    lentos = [f"{k}" for k, e in enumerate(es, 1) if len(e["t"].split()) > 17]
    if lentos:
        av.append(f"planos de más de 7 s (parte la frase en dos): {', '.join(lentos)}")
    media = pal / len(es) / 2.42
    if media > 4.8:
        av.append(f"cada plano dura {media:.1f} s de media; la meta es 3-4,8")
    txt = sum(1 for e in es if e["plano"] in ("escena", "libre", "retrato", "idea") and not (e.get("titulo") or e.get("nombre") or e.get("sello") or e.get("dice") or e.get("tachar")))
    if txt > len(es) * 0.3:
        av.append(f"{txt} de {len(es)} planos no llevan texto ni marca: que el dibujo EXPLIQUE la frase")
    dif = len({e["plano"] for e in es})
    if len(es) > 25 and dif < 6:
        av.append(f"solo {dif} plantillas distintas: falta variedad")
    if "suscr" in " ".join(e["t"].lower() for e in es[:12]):
        av.append("pide suscripción en la apertura")
    if "{LARGO}" in g.get("descripcion", ""):
        av.append("{LARGO} en el propio largo; usa {URL:carpeta} para enlazar otro largo")
    av += revisar_misterio(es, corto=False)
    for k, f in pide_esperar(es):
        av.append(f"pide esperar («{f}», plano {k}): se da a entender, nunca se dice")
    n = m = 0
    for e in es:
        n = 0 if e.get("cap") else n
        n += len(e["t"].split())
        m = max(m, n)
    if m / 2.42 > 100:
        av.append(f"hay un capítulo de ~{m / 2.42:.0f} s sin re-gancho (máx. 60-90 s)")
    return [f"largo: {a}" for a in av]


class _Donde(tuple):
    def __str__(self):
        return f"{self[0]} plano {self[1]}"


def _publicacion_shorts(g):
    for i, s in enumerate(g.get("shorts") or [], 1):
        for k in ("titulo", "descripcion"):
            if not isinstance(s.get(k), str) or not s[k].strip():
                raise Mal(f"short {i}: falta «{k}»")


def _publicacion_solo_short(g):
    """Un video que es solo un short: un bloque en «shorts», sin largo ni miniatura; su título es el del short."""
    sh = g.get("shorts")
    if g.get("largo") or not isinstance(sh, list) or len(sh) != 1 or not isinstance(sh[0], dict):
        raise Mal(SOLO_SHORT)
    _publicacion_shorts(g)
    g.pop("miniatura", None)
    g.update(titulo=sh[0]["titulo"], descripcion=sh[0]["descripcion"], etiquetas=g.get("etiquetas") or sh[0].get("etiquetas") or [])


def _publicacion(g):
    """Título, descripción y miniatura: sin ellos el video se cae al final, después de dibujar y grabar."""
    for k in ("titulo", "descripcion"):
        if not isinstance(g.get(k), str) or not g[k].strip():
            raise Mal(f"falta «{k}» (el {'título' if k == 'titulo' else 'texto de la descripción'} del video)")
    g.setdefault("etiquetas", [])
    m = g.get("miniatura")
    if not isinstance(m, dict):
        raise Mal("falta «miniatura» (mira la del guion de ejemplo del estilo)")
    if m.get("palabra"):
        if not (m.get("fondo") or m.get("prompt")):
            raise Mal("miniatura: falta «fondo» (o «prompt»): la ilustración en inglés")
    else:
        if not m.get("texto"):
            raise Mal("miniatura: falta «texto» (1 o 2 líneas cortas) o «palabra»")
        if not m.get("fondo"):
            raise Mal("miniatura: falta «fondo» (el paisaje o lugar, en inglés)")
        if len(m.get("personajes") or []) > 3:
            raise Mal("miniatura: como mucho 3 personajes")
    _publicacion_shorts(g)


def nombre_plano(bloque: int, n: int) -> str:
    """Cómo se nombra un plano en los mensajes: «3» en el largo, «short 1 plano 3» en un short."""
    return f"short {bloque} plano {n}" if bloque else str(n)


def _de_ajustes(g, fotos, tope_dibujos):
    """Avisos de lo que el guion pide y los ajustes de la persona no dejan."""
    av = []
    if not fotos:
        for b, es in enumerate([g["escenas"], *(s["escenas"] for s in g.get("shorts", []))]):
            donde = f"short {b}, " if b else ""
            av += [f"{donde}plano {k}: es una foto de archivo y las fotos están apagadas en Ajustes"
                   for k, e in enumerate(es, 1) if e.get("archivo")]
    if tope_dibujos and len(g["dibujos"]) > tope_dibujos:
        av.append(f"hay {len(g['dibujos'])} dibujos y con la calidad Liviana el tope es {tope_dibujos}: "
                  "arma los demás planos con mapas o plantillas")
    return av


def armar(carpeta, tema, fotos: bool = True, tope_dibujos: int | None = None, solo_short: bool = False):
    """`fotos` y `tope_dibujos` salen de los ajustes (motores.perfiles.limites): solo agregan avisos.
    `solo_short` (es_solo_short): el guion no lleva largo; queda con `escenas` vacías y un solo short."""
    carpeta = Path(carpeta)
    g = yaml.safe_load((carpeta / "guion.yaml").read_text(encoding="utf-8"))
    (_publicacion_solo_short if solo_short else _publicacion)(g)
    g["motor"] = "explicador"
    g["formas"] = {}
    g.setdefault("dibujos", {})
    for n, d in g["dibujos"].items():
        if isinstance(d, str):
            d = g["dibujos"][n] = {"p": d}
        if not d.get("p"):
            raise Mal(f"dibujo «{n}»: falta «p» (descripción en inglés)")
        for quien, aspecto in g.get("personajes", {}).items():  # «{ciceron}» -> siempre la misma descripción: se le reconoce de un plano a otro
            d["p"] = d["p"].replace("{" + quien + "}", aspecto)
        if re.search(r"[{}]", d["p"]):
            raise Mal(f"dibujo «{n}»: personaje sin describir en «personajes»: {d['p'][:80]}")
        if not re.fullmatch(r"[a-z0-9_]+", n) or n.endswith("__v"):
            raise Mal(f"dibujo «{n}»: el nombre va en minúsculas, sin tildes ni espacios")
        d.setdefault("tipo", "suelto")
        if d["tipo"] not in ("suelto", "escena"):
            raise Mal(f"dibujo «{n}»: tipo «{d['tipo']}»; es «suelto» o «escena»")
        if d.get("fondo") and d["fondo"] not in tema["fondos"]:
            raise Mal(f"dibujo «{n}»: fondo «{d['fondo']}» desconocido")
    largo = g.pop("largo", None)
    g["escenas"] = []
    bloques = ([] if solo_short else [("largo", largo, False)]) + [(f"short {i + 1}", s.pop("planos", None), True) for i, s in enumerate(g.get("shorts", []))]
    previo = None
    for nombre, planos, vertical in bloques:
        if not planos:
            raise Mal(f"{nombre}: no tiene planos")
        for k, p in enumerate(planos):
            previo = _plano(p, _Donde((nombre, k + 1, k)), tema, g, previo, vertical)
        if vertical:
            g["shorts"][int(nombre.split()[1]) - 1]["escenas"] = planos
        else:
            g["escenas"] = planos
    sobran = set(g["dibujos"]) - {n for b in [g, *g.get("shorts", [])] for p in b["escenas"] for n in p["_dibujos"]}
    g["formas"] = {k: sorted(v) for k, v in g["formas"].items()}
    avisos = ([] if solo_short else revisar_largo(g, tema)) + [
        a for i, s in enumerate(g.get("shorts", []), 1) for a in revisar_short(i, s, g, solo_short)]
    avisos += _de_ajustes(g, fotos, tope_dibujos)
    if sobran:
        avisos.append("dibujos que no se usan: " + ", ".join(sorted(sobran)))
    (carpeta / "guion.json").write_text(json.dumps(g, ensure_ascii=False, indent=1), encoding="utf-8")
    return g, avisos


def resumen(g):
    """Líneas legibles: planos, palabras y duración de cada parte, y cuántos dibujos hay que hacer."""
    sal = []
    for nombre, es in [("largo", g["escenas"])] + [(f"short {i + 1}", s["escenas"]) for i, s in enumerate(g.get("shorts", []))]:
        if not es:   # un video que es solo un short no tiene largo
            continue
        pal = sum(len(e["t"].split()) for e in es)
        sal.append(f"{nombre}: {len(es)} planos, {pal} palabras (~{pal / 2.42 / 60:.1f} min), {pal / len(es) / 2.42:.1f} s por plano")
    sal.append(f"dibujos: {len(g['dibujos'])} ({sum(len(v) for v in g['formas'].values()) + sum(1 for n in g['dibujos'] if n not in g['formas'])} con las versiones verticales)")
    return sal
