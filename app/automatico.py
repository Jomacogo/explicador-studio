"""El trabajo automático: tema → guion → dibujos → elegir → voz → revisar → montaje.

Cada paso mira primero cómo está la carpeta y se salta si ya está hecho, así que «Seguir con Claude» retoma donde
quedó. Claude decide (tema, guion, qué dibujo, qué miniatura, qué arreglar); el motor dibuja, graba y monta. Lo que
la persona eligió o escribió a mano no lo toca. Lo que hizo Claude se anota en `trabajo/claude/hecho.json`.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from pathlib import Path

import yaml
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from ruamel.yaml.error import YAMLError

from app import claude, elegir, encargos, estimar, guiones, proyectos, revision
from app.trabajos import _claude_de, ordenes
from motor import archivo, disco

log = logging.getLogger("explicador")
VUELTAS_GUION = 3
ERRORES_YAML = (yaml.YAMLError, YAMLError)   # el de PyYAML y el de ruamel


class Detenido(Exception):
    """La persona detuvo el trabajo: no se aplica nada más."""


class Falla(Exception):
    """El trabajo no puede seguir; el texto es lo que ve la persona."""


# --- «Lo que hizo Claude» -------------------------------------------------------------------------

def _hecho_json(c: Path) -> Path:
    return c / "trabajo" / "claude" / "hecho.json"


def hecho(c: Path) -> list[dict]:
    d = proyectos._json(_hecho_json(c))
    return d if isinstance(d, list) else []


def anotar(c: Path, fase: str, texto: str) -> None:
    f = _hecho_json(c)
    f.parent.mkdir(parents=True, exist_ok=True)
    d = hecho(c) + [{"fase": fase, "texto": texto, "cuando": datetime.now().isoformat(timespec="seconds")}]
    proyectos.escribir_json(f, d)


# --- estimación -----------------------------------------------------------------------------------

def _pendientes(cfg, p: dict, c: Path) -> set[str]:
    est, short = p["estado"], proyectos.es_short(p)
    cl = p.get("claude") if isinstance(p.get("claude"), dict) else {}
    pend = set()
    if p.get("aleatorio") and not (p.get("tema") or "").strip():
        pend.add("tema")
    if est["guion"] != "hecho":
        pend.add("guion")
    if est["dibujos"] == "pendiente":
        pend.add("dibujos")
    if not short and not (c / "miniatura.png").exists():
        pend.add("miniatura")
    if est["dibujos"] != "hecho" or not (short or cl.get("miniatura") or proyectos.a_mano(p)["miniatura"]):
        pend.add("elegir")
    for paso, fase in (("voz", "voz"), ("revisar", "revisar"), ("listo", "montaje")):
        if est[paso] != "hecho":
            pend.add(fase)
    return pend


def estimacion(cfg, id: str) -> list[tuple[str, int]]:
    """Las fases que le faltan a este video, con sus segundos."""
    p = proyectos.leer(cfg, id)
    c = proyectos.carpeta(cfg, id)
    g = proyectos._json(c / "guion.json")
    if p["estado"]["guion"] != "hecho" or not isinstance(g, dict):
        o = p.get("opciones") if isinstance(p.get("opciones"), dict) else {}
        a, b = o.get("palabras") or proyectos.palabras_de(cfg, p.get("estilo") or "", "medio")
        g = estimar.g_aproximado(0, 1) if proyectos.es_short(p) else estimar.g_aproximado(round((a + b) / 2), int(o.get("shorts", 2)))
    return estimar.fases_auto(g, _pendientes(cfg, p, c), bool(p.get("aleatorio")), nivel=cfg.dibujos_calidad, voz=cfg.voz_modelo)


def fases_sacar(cfg, id: str, cuantos: int) -> list[tuple[str, int]]:
    g = proyectos._json(proyectos.carpeta(cfg, id) / "guion.json")
    return estimar.fases_sacar_shorts(g if isinstance(g, dict) else {}, cuantos, nivel=cfg.dibujos_calidad, voz=cfg.voz_modelo)


def fases_cambio() -> list[tuple[str, int]]:
    return [("cambio", round(estimar.CLAUDE_GUION_S + 200 * estimar.CLAUDE_GUION_POR_PALABRA))]


# --- piezas ---------------------------------------------------------------------------------------

def _vivo(t) -> None:
    if t.estado != "corriendo":
        raise Detenido()


def _base(n: str) -> str:
    return n.removesuffix("__v")


def _pedir(cola, t, c: Path, e: encargos.Encargo, fase: str, reg) -> claude.Resultado:
    fijos = {_base(n) for n in proyectos.a_mano(_leer(cola.cfg, t.proyecto))["dibujos"]}
    antes = {n: d for n, d in guiones.dibujos_def(c).items() if n in fijos}
    r = cola._claude(t, c, e, fase, reg)
    _vivo(t)
    if r.error:
        raise Falla(f"Claude no pudo terminar «{fase}»: {r.error}")
    _devolver_dibujos(c, antes)
    if t.intactos:
        _devolver_lo_de_antes(t, c)
    return r


def _devolver_lo_de_antes(t, c: Path) -> None:
    """Mientras se sacan shorts, el largo, los shorts y los dibujos que ya había quedan como estaban."""
    f = c / "guion.yaml"
    try:
        ahora = f.read_text("utf-8")
        texto, _, toco = guiones.solo_lo_nuevo(t.intactos[0], ahora, t.intactos[1])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, *ERRORES_YAML):
        return   # todavía no se puede leer: Claude lo corrige y se vuelve a mirar
    if texto != ahora:
        disco.escribir(f, texto)
    if toco:
        anotar(c, "guion", "Dejé como estaban el video largo y los shorts que ya había.")


def _devolver_dibujos(c: Path, antes: dict) -> None:
    """Un dibujo que eligió la persona no cambia de prompt: si Claude lo tocó, vuelve a como estaba."""
    ahora = guiones.dibujos_def(c)
    for n, d in antes.items():
        if n in ahora and ahora[n] != d:
            try:
                guiones.poner_dibujo(c, n, d)
            except (OSError, KeyError, TypeError):
                continue
            anotar(c, "elegir", f"Dejé como estaba el dibujo {n}, que elegiste tú.")


def _soltar_cambiados(cfg, pid: str) -> None:
    """Los dibujos que cambiaron de prompt (sin candidatos con el prompt nuevo) pierden su elección vieja, salvo los
    elegidos a mano: así se dibujan candidatos nuevos y Claude elige otra vez."""
    cands, _ = _candidatos(cfg, pid)
    el = elegir._elegidos(proyectos.carpeta(cfg, pid))   # la lista no muestra una elección sin candidatos
    fijos = set(proyectos.a_mano(_leer(cfg, pid))["dibujos"])
    viejos = {n for n, s in cands.items() if not s and n in el and n not in fijos}
    if viejos:
        elegir.quitar(cfg, pid, viejos)


FASE_DEL_MOTOR = {"dibujos": "dibujos", "miniatura": "miniatura", "voz": "voz", "revisar": "revisar",
                  "largo": "montaje", "shorts": "montaje", "paquetes": "montaje"}


def _motor(cola, t, c: Path, tipo: str, estilo: str, reg, prog, opciones: dict | None = None) -> None:
    de_short = {"tipo": "short"} if proyectos.es_short(_leer(cola.cfg, t.proyecto)) else {}
    lista = ordenes(tipo, c, {**(opciones or {}), **de_short}, semillas=cola.semillas())
    if tipo == "dibujos" and (c / "miniatura.png").exists() and not revision.miniatura_vieja(c):   # la ya elegida no se rehace
        lista = [o for o in lista if o[0] != "miniatura"]
    for orden in lista:
        _vivo(t)
        if orden[0] in FASE_DEL_MOTOR:   # se avisa al empezar: el motor no dice nada mientras hace las capturas
            texto = "Haciendo las capturas" if orden[0] == "revisar" else None
            cola._avance_dict(t, {"fase": FASE_DEL_MOTOR[orden[0]], "hecho": 0, "total": 0, "texto": texto})
        if not cola._paso_motor(t, c, orden, estilo, reg, prog):
            raise Detenido()   # el error ya quedó en el trabajo (o se canceló)
    _vivo(t)


def _guardar_claude(cfg, pid: str, **cambios) -> None:
    proyectos.actualizar(cfg, pid, lambda p: _claude_de(p).update(cambios))


def _leer(cfg, pid: str) -> dict:
    return proyectos.leer(cfg, pid)


# --- pasos ----------------------------------------------------------------------------------------

def _paso_tema(cola, t, c, p, reg) -> dict:
    cfg, pid = cola.cfg, t.proyecto
    if not p.get("aleatorio") or (p.get("tema") or "").strip():
        return p
    r = _pedir(cola, t, c, encargos.preparar(cfg, c, p, "tema"), "tema", reg)
    d = r.datos if isinstance(r.datos, dict) else {}
    tema = str(d.get("tema") or "").strip()[:200]
    if not tema:
        raise Falla("Claude no eligió un tema. Prueba otra vez con «Seguir con Claude».")
    pregunta = str(d.get("pregunta") or "").strip()[:300]
    proyectos.actualizar(cfg, pid, lambda q: q.update(tema=tema, pregunta=pregunta))
    por_que = str(d.get("por_que") or "").strip()
    anotar(c, "tema", f"Elegí el tema «{tema}».{' ' + por_que if por_que else ''}")
    return _leer(cfg, pid)


def _corregir_hasta_armar(cola, t, c, p, reg, con_avisos: bool, ya_estaban: list[str] = ()) -> tuple[dict, int]:
    """Analiza el guion y, mientras no se pueda armar (o tenga avisos, si `con_avisos`), se lo devuelve a Claude.
    `ya_estaban`: avisos de antes que no se le piden (de lo que no puede tocar)."""
    cfg, pid = cola.cfg, t.proyecto
    tema = guiones._tema(cfg, pid)

    def analizar() -> dict:
        a = guiones.analizar(c, tema, cfg)
        return {**a, "avisos": [x for x in a["avisos"] if x not in ya_estaban]}
    a = analizar()
    vueltas = 0
    while (not a["ok"] or (a["avisos"] and con_avisos)) and vueltas < VUELTAS_GUION:
        vueltas += 1
        avisos = [a["error"]] if a["error"] else (a["avisos"] or ["No hay guion.yaml en la carpeta del video."])
        _pedir(cola, t, c, encargos.preparar(cfg, c, p, "corregir", avisos=avisos), "guion", reg)
        _cuidar_fijos(cola, t, c, p, reg)
        a = analizar()
    if not a["ok"]:
        raise Falla(f"El guion que escribió Claude no se puede armar: {a['error'] or 'no hay guion.yaml'}")
    return a, vueltas


def _g_yaml(c: Path) -> dict | None:
    """Los textos de guion.yaml tal como están (aunque todavía no se pueda armar)."""
    try:
        d = yaml.safe_load((c / "guion.yaml").read_text("utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(d, dict):
        return None
    shorts = [{"escenas": s.get("planos") or []} for s in d.get("shorts") or [] if isinstance(s, dict)]
    return {"escenas": d.get("largo") or [], "shorts": shorts}


def _cuidar_fijos(cola, t, c, p, reg) -> None:
    """Si Claude cambió un texto escrito a mano: se lo pide de vuelta una vez y, si no, lo pone el programa."""
    fijos = proyectos.a_mano(_leer(cola.cfg, t.proyecto))["planos"]
    g = _g_yaml(c)
    if not fijos or g is None or not encargos.textos_fijos_perdidos(g, fijos):
        return
    perdidos = encargos.textos_fijos_perdidos(g, fijos)
    _pedir(cola, t, c, encargos.preparar(cola.cfg, c, p, "corregir", mantener=perdidos,
                                         avisos=["Cambiaste textos que escribió la persona: déjalos como estaban."]), "guion", reg)
    g = _g_yaml(c)
    for f in encargos.textos_fijos_perdidos(g, fijos) if g is not None else []:
        try:
            guiones.cambiar_texto(c, f["bloque"], f["n"], f["t"])
        except (KeyError, ValueError):
            continue
        donde = "" if f["bloque"] == "largo" else f" del short {f['bloque'].removeprefix('short')}"
        anotar(c, "guion", f"Puse otra vez tu texto en el plano {f['n']}{donde}.")


def _paso_guion(cola, t, c, p, reg) -> dict:
    cfg, pid = cola.cfg, t.proyecto
    if not (c / "guion.yaml").exists():
        _guardar_claude(cfg, pid, guion_pendiente=True)   # antes: si se detiene a mitad, lo escrito sigue siendo de Claude
        _pedir(cola, t, c, encargos.preparar(cfg, c, p, "guion"), "guion", reg)
        anotar(c, "guion", "Escribí el guion.")
        p = _leer(cfg, pid)
    pendiente = bool((p.get("claude") or {}).get("guion_pendiente")) if isinstance(p.get("claude"), dict) else False
    a, vueltas = _corregir_hasta_armar(cola, t, c, p, reg, con_avisos=pendiente)
    if pendiente:
        _guardar_claude(cfg, pid, guion_pendiente=False)
        if a["avisos"]:
            anotar(c, "guion", "Quedaron avisos: " + "; ".join(a["avisos"]))
        elif vueltas:
            anotar(c, "guion", f"Corregí los avisos del guion ({vueltas} {'vuelta' if vueltas == 1 else 'vueltas'}).")
    return _leer(cfg, pid)


def _candidatos(cfg, pid: str) -> tuple[dict[str, list[int]], dict]:
    lista = elegir.lista(cfg, pid)
    return {d["nombre"]: [x["semilla"] for x in d["candidatos"]] for d in lista}, {d["nombre"]: d.get("elegido") for d in lista}


def _sin_elegir(cfg, pid: str) -> dict[str, list[int]]:
    cands, el = _candidatos(cfg, pid)
    return {n: s for n, s in cands.items() if len(s) > 1 and el.get(n) not in s}


def _visible(n: str) -> str:
    """El nombre de un dibujo como lo muestra la pantalla: «casa__v» es «casa vertical»."""
    return f"{n[:-3]} vertical" if n.endswith("__v") else n


def _raro(c: Path, fase: str) -> None:
    anotar(c, fase, f"Claude no respondió bien en {ETIQUETA[fase]}; seguí con lo seguro.")


ETIQUETA = {"elegir": "elegir los dibujos", "miniatura": "la miniatura", "revisar": "la revisión"}
VUELTAS_DIBUJOS = 2
VUELTAS_REVISAR = 2


def _elegir_dibujos(cola, t, c, reg, prog, con_rehacer: bool = True) -> None:
    """Claude elige entre los candidatos; lo que pide rehacer se vuelve a dibujar (hasta 2 vueltas)."""
    cfg, pid = cola.cfg, t.proyecto
    vuelta = 0
    while sin := _sin_elegir(cfg, pid):
        p = _leer(cfg, pid)
        r = _pedir(cola, t, c, encargos.preparar(cfg, c, p, "elegir_dibujos", candidatos=sin), "elegir", reg)
        p = _leer(cfg, pid)   # la persona pudo elegir algo mientras Claude pensaba: eso manda
        fijos = set(proyectos.a_mano(p)["dibujos"])
        util = isinstance(r.datos, dict) and isinstance(r.datos.get("elegidos"), dict)
        elegidos, rehacer, motivos = encargos.validar_eleccion(r.datos, sin, fijos)
        if not util:
            _raro(c, "elegir")
        if not con_rehacer or vuelta >= VUELTAS_DIBUJOS:
            rehacer = []
        if elegidos:
            elegir.guardar(cfg, pid, elegidos)
            cl = p.get("claude") if isinstance(p.get("claude"), dict) else {}
            _guardar_claude(cfg, pid, dibujos={**(cl.get("dibujos") or {}), **elegidos})
        for n, m in motivos.items():
            anotar(c, "elegir", f"{_visible(n)}: {m}")
        if not rehacer:
            resto = {n: s[0] for n, s in _sin_elegir(cfg, pid).items()}
            if resto:
                elegir.guardar(cfg, pid, resto)
                if util:
                    for n in resto:
                        anotar(c, "elegir", f"Elegí el primer candidato de {_visible(n)}.")
            return
        vuelta += 1
        quitar = set(rehacer)
        elegir.quitar(cfg, pid, quitar)
        _corregir_hasta_armar(cola, t, c, _leer(cfg, pid), reg, con_avisos=False)   # pudo arreglar sus prompts
        cands, _ = _candidatos(cfg, pid)
        nombres = list(rehacer) + [n for n, s in cands.items() if not s and n not in quitar]
        semillas = elegir.semillas_nuevas([s for n in nombres for s in cands.get(n) or []])
        anotar(c, "elegir", f"Pedí otros dibujos de {', '.join(map(_visible, rehacer))}.")
        _motor(cola, t, c, "otros", p["estilo"], reg, prog, {"nombres": nombres, "semillas": semillas})


def _elegir_miniatura(cola, t, c, reg) -> None:
    cfg, pid = cola.cfg, t.proyecto
    p = _leer(cfg, pid)
    cl = p.get("claude") if isinstance(p.get("claude"), dict) else {}
    if proyectos.a_mano(p)["miniatura"] or cl.get("miniatura"):
        return
    archivos = [m["archivo"] for m in revision.miniaturas(cfg, pid)]
    if len(archivos) > 1:
        r = _pedir(cola, t, c, encargos.preparar(cfg, c, p, "miniatura"), "elegir", reg)
        if proyectos.a_mano(_leer(cfg, pid))["miniatura"]:   # la eligió la persona mientras Claude pensaba
            return
        el = encargos.validar_miniatura(r.datos, archivos)
        if not el:
            _raro(c, "miniatura")
        else:
            if el != "miniatura.png":
                revision.elegir_miniatura(cfg, pid, el)
            por_que = str((r.datos or {}).get("por_que") or "").strip()
            anotar(c, "miniatura", f"Elegí la miniatura {el}.{' ' + por_que if por_que else ''}")
    _guardar_claude(cfg, pid, miniatura=True)


def _aplicar(cola, t, c, reg, prog) -> None:
    """Después de un cambio al guion: los dibujos nuevos (elegidos sin rehacer) y la voz de lo que cambió."""
    cfg, pid = cola.cfg, t.proyecto
    _soltar_cambiados(cfg, pid)
    cands, _ = _candidatos(cfg, pid)
    faltan = [n for n, s in cands.items() if not s]
    p = _leer(cfg, pid)
    if faltan:
        _motor(cola, t, c, "otros", p["estilo"], reg, prog, {"nombres": faltan, "semillas": cola.semillas()})
        _elegir_dibujos(cola, t, c, reg, prog, con_rehacer=False)
        p = _leer(cfg, pid)
    if p["estado"]["voz"] != "hecho":
        _motor(cola, t, c, "voz", p["estilo"], reg, prog)


def _paso_revisar(cola, t, c, reg, prog) -> None:
    """Capturas → Claude las mira y arregla → se rehace lo cambiado → otra mirada (hasta 2 vueltas)."""
    cfg, pid = cola.cfg, t.proyecto
    for _ in range(VUELTAS_REVISAR):
        p = _leer(cfg, pid)
        if p["estado"]["revisar"] != "hecho":
            _motor(cola, t, c, "revisar", p["estilo"], reg, prog)
        g = proyectos._json(c / "guion.json") or {}
        camb = encargos.cambiados(c, g)
        if not camb:
            break
        r = _pedir(cola, t, c, encargos.preparar(cfg, c, p, "revisar", cambiados=camb), "revisar", reg)
        encargos.guardar_revisado(c, g)
        d = r.datos if isinstance(r.datos, dict) else None
        if d is None or not isinstance(d.get("planos_cambiados"), list):
            _raro(c, "revisar")
        elif str(d.get("resumen") or "").strip():
            anotar(c, "revisar", str(d["resumen"]).strip())
        _cuidar_fijos(cola, t, c, p, reg)
        _corregir_hasta_armar(cola, t, c, p, reg, con_avisos=False)
        if not encargos.cambiados(c, proyectos._json(c / "guion.json") or {}):
            break
        _aplicar(cola, t, c, reg, prog)
    p = _leer(cfg, pid)
    if p["estado"]["voz"] != "hecho":
        _aplicar(cola, t, c, reg, prog)
        p = _leer(cfg, pid)
    if p["estado"]["revisar"] != "hecho":   # capturas al día de lo último que cambió
        _motor(cola, t, c, "revisar", p["estilo"], reg, prog)


# --- el recorrido ---------------------------------------------------------------------------------

def correr(cola, t, c: Path, reg, prog) -> None:
    cfg, pid = cola.cfg, t.proyecto
    try:
        _guardar_claude(cfg, pid, pausa_hasta=None, auto=True)   # «auto»: este video lo lleva Claude (para «Seguir con…»)
        p = _leer(cfg, pid)
        if _a_medias(p):   # quedaron shorts nuevos sin terminar: lo que ya estaba sigue sin tocarse
            t.intactos = _intactos_de(c, p["claude"]["shorts_antes"])
        p = _paso_tema(cola, t, c, p, reg)
        _vivo(t)
        p = _paso_guion(cola, t, c, p, reg)
        _vivo(t)
        _hasta_el_final(cola, t, c, p, reg, prog)
    except Detenido:
        return
    except Falla as e:
        with cola._lock:
            if t.estado == "corriendo":
                cola._cambiar(t, "error", str(e))
    except claude.LimiteDeUso as e:
        _pausar(cola, t, e.hasta)


def _hasta_el_final(cola, t, c: Path, p: dict, reg, prog) -> None:
    """Con el guion ya listo: dibujos → elegir → miniatura → voz → revisar → montaje, saltando lo que ya está hecho."""
    cfg, pid = cola.cfg, t.proyecto
    if p["estado"]["dibujos"] == "pendiente":
        _soltar_cambiados(cfg, pid)   # p. ej. tras «Rehacer lo que cambió»: los de prompt nuevo se eligen otra vez
        _motor(cola, t, c, "dibujos", p["estilo"], reg, prog)
        p = _leer(cfg, pid)
    _elegir_dibujos(cola, t, c, reg, prog)
    _vivo(t)
    if not proyectos.es_short(p):
        if revision.miniatura_vieja(c):   # cambió el texto de la miniatura: otras variantes y otra elección
            _motor(cola, t, c, "miniatura", p["estilo"], reg, prog)
            _guardar_claude(cfg, pid, miniatura=False)
        _elegir_miniatura(cola, t, c, reg)
    _vivo(t)
    p = _leer(cfg, pid)
    if p["estado"]["voz"] != "hecho":
        _motor(cola, t, c, "voz", p["estilo"], reg, prog)
    _paso_revisar(cola, t, c, reg, prog)
    p = _leer(cfg, pid)
    _vivo(t)
    if p["estado"]["listo"] != "hecho":
        _motor(cola, t, c, "listo", p["estilo"], reg, prog)
    cerrar_shorts(cfg, pid)
    with cola._lock:
        if t.estado == "corriendo":
            cola._cambiar(t, "hecho")


def _pausar(cola, t, hasta: float | None, seguir_sola: bool = True, que: str = "el cambio") -> None:
    """`seguir_sola` (el video con Claude): queda guardada en el video y sigue sola. Un cambio no: se vuelve a pedir."""
    with cola._lock:
        if t.estado != "corriendo":
            return
    if seguir_sola:
        _guardar_claude(cola.cfg, t.proyecto, pausa_hasta=hasta)
    with cola._lock:
        if t.estado != "corriendo":
            return
        cuando = cola.programar(t.proyecto, hasta) if hasta and seguir_sola else None
        msg = "En pausa: se acabó la cuota de Claude."
        if cuando:
            msg += f" Sigue sola a las {datetime.fromtimestamp(cuando):%H:%M} si dejas el programa abierto."
        elif hasta and not seguir_sola:
            msg += f" Vuelve a pedir {que} después de las {datetime.fromtimestamp(hasta):%H:%M}."
        t.reanudar_en = cuando
        cola._cambiar(t, "pausado", msg)


# --- pedirle un cambio a Claude -------------------------------------------------------------------

def _ultimo_cambio_json(c: Path) -> Path:
    return c / "trabajo" / "claude" / "ultimo_cambio.json"


def _fijos_tras_cambio(cfg, pid: str, c: Path) -> None:
    """Un texto escrito a mano que la persona pidió cambiar queda fijo con su texto nuevo."""
    g = _g_yaml(c)
    if g is None:
        return
    bloques = dict(encargos._bloques(g))

    def cambiar(p: dict) -> None:
        m = proyectos.a_mano(p)
        nuevos = []
        for f in m["planos"]:
            es = bloques.get(f["bloque"]) or []
            if f["t"] in [e.get("t") for e in es]:
                nuevos.append(f)
            elif 1 <= f["n"] <= len(es) and es[f["n"] - 1].get("t"):
                nuevos.append({**f, "t": es[f["n"] - 1]["t"]})
        p["a_mano"] = {**m, "planos": nuevos}
    proyectos.actualizar(cfg, pid, cambiar)


def _antes_del_cambio(cfg, pid: str, c: Path, p: dict) -> None:
    """En un video que no hizo Claude, lo de antes del cambio ya está visto y la miniatura es de la persona:
    «Rehacer lo que cambió» revisa solo lo que cambie y no elige otra miniatura."""
    elegir.fijar_unicos(cfg, pid)   # «Hacer todo» deja un candidato por dibujo: que no se vuelvan a pedir
    g = proyectos._json(c / "guion.json")
    if isinstance(g, dict) and not (c / "trabajo" / "claude" / "revisado.json").exists():
        encargos.guardar_revisado(c, g)
    cl = p.get("claude") if isinstance(p.get("claude"), dict) else {}
    if (c / "miniatura.png").exists() and not (cl.get("auto") or p.get("aleatorio") or cl.get("miniatura")):
        proyectos.marcar_a_mano(cfg, pid, miniatura=True)
    revision.anotar_miniatura(c, solo_si_falta=True)   # para saber después si el cambio tocó la miniatura


def cambiar(cola, t, c: Path, reg, prog) -> None:
    """Un cambio que pidió la persona: Claude lo hace en guion.yaml; lo cambiado se rehace después."""
    cfg, pid = cola.cfg, t.proyecto
    o = t.opciones
    try:
        if not (c / "guion.yaml").exists():
            raise Falla("Primero hace falta un guion.")
        p = _leer(cfg, pid)
        _antes_del_cambio(cfg, pid, c, p)
        e = encargos.preparar(cfg, c, p, "cambio", pedido=o.get("pedido"), bloque=o.get("bloque"), n=o.get("n"))
        r = _pedir(cola, t, c, e, "cambio", reg)
        d = r.datos if isinstance(r.datos, dict) else {}
        _fijos_tras_cambio(cfg, pid, c)
        _corregir_hasta_armar(cola, t, c, _leer(cfg, pid), reg, con_avisos=False)
        planos = [x for x in d.get("planos_cambiados") or [] if isinstance(x, str)] if isinstance(d.get("planos_cambiados"), list) else []
        resumen = str(d.get("resumen") or "").strip()
        f = _ultimo_cambio_json(c)
        f.parent.mkdir(parents=True, exist_ok=True)
        proyectos.escribir_json(f, {"pedido": o.get("pedido"), "planos_cambiados": planos, "resumen": resumen,
                                    "cuando": datetime.now().isoformat(timespec="seconds")})
        anotar(c, "cambio", resumen or f"Hice el cambio que pediste: {o.get('pedido')}")
        with cola._lock:
            if t.estado == "corriendo":
                cola._cambiar(t, "hecho")
    except Detenido:
        return
    except Falla as e:
        with cola._lock:
            if t.estado == "corriendo":
                cola._cambiar(t, "error", str(e))
    except claude.LimiteDeUso as e:
        _pausar(cola, t, e.hasta, seguir_sola=False)


# --- sacar shorts de un largo terminado -----------------------------------------------------------
# Lo que se pide es agregar: mientras el guion nuevo no se pueda armar, el video vuelve a quedar como estaba. Después,
# `claude.shorts_antes` (cuántos shorts había) dice que hay shorts nuevos a medias, que «Seguir con Claude» termina.

MAX_SHORTS = 6
CUANTOS = "Elige 1, 2 o 3 shorts."


FOTOS = "Este video usa fotos de archivo y están apagadas en Ajustes: enciéndelas para sacar shorts."


def _tiene_marca(p: dict) -> bool:
    cl = p.get("claude") if isinstance(p.get("claude"), dict) else {}
    return isinstance(cl.get("shorts_antes"), int)


def _a_medias(p: dict) -> bool:
    """Hay shorts nuevos sin terminar. Si la persona ya terminó el video a mano, no."""
    return _tiene_marca(p) and p["estado"]["listo"] != "hecho"


def cerrar_shorts(cfg, pid: str) -> None:
    """El video quedó terminado, con Claude o a mano: ya no hay shorts a medias."""
    p = _leer(cfg, pid)
    if _tiene_marca(p) and p["estado"]["listo"] == "hecho":
        _guardar_claude(cfg, pid, shorts_antes=None)


def _faltan_fotos(cfg, g: dict) -> bool:
    if cfg.fotos_archivo:
        return False
    cache = cfg.datos / "cache" / "commons"
    planos = [e for b in [g, *(g.get("shorts") or [])] for e in b.get("escenas") or []]
    return any(archivo.sin_bajar(e, cache) for e in planos)


def no_se_puede_sacar(cfg, id: str, cuantos: int) -> str | None:
    """Por qué no se pueden sacar `cuantos` shorts de este video, o None si se puede."""
    p, c = proyectos.leer(cfg, id), proyectos.carpeta(cfg, id)
    if _a_medias(p):
        return "Hay shorts nuevos a medias en este video: termínalos en Crear video."
    g = proyectos._json(c / "guion.json")
    if p["estado"]["listo"] != "hecho" or not isinstance(g, dict) or not g.get("escenas") or not (c / "guion.yaml").exists():
        return "Primero termina el video largo."
    if _faltan_fotos(cfg, g):   # el motor se negaría al dibujar, con la cuota ya gastada
        return FOTOS
    n = len(g.get("shorts") or [])
    if n + cuantos > MAX_SHORTS:
        return f"Este video ya tiene {n} shorts; el máximo es {MAX_SHORTS}."
    return None


def para_sacar(cfg, id: str) -> dict:
    """Lo que muestra la Biblioteca: si se pueden sacar shorts, hasta cuántos y cuánto tarda cada opción."""
    motivos = {n: no_se_puede_sacar(cfg, id, n) for n in (1, 2, 3)}
    cabe = [n for n, m in motivos.items() if m is None]
    return {"puede": bool(cabe), "a_medias": _a_medias(proyectos.leer(cfg, id)), "hasta": max(cabe, default=0),
            "aviso": FOTOS if motivos[1] == FOTOS else None,
            "segundos": [sum(s for _, s in fases_sacar(cfg, id, n)) for n in cabe]}


def _intactos_de(c: Path, antes: int) -> tuple[str, int] | None:
    try:
        texto = (c / "guion.yaml").read_text("utf-8")
        nuevos = len((_g_yaml(c) or {}).get("shorts") or []) - antes
        return (guiones.sin_shorts_desde(texto, antes), nuevos) if nuevos > 0 else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, *ERRORES_YAML):
        return None


def _titulos_nuevos(c: Path, antes: int) -> list[str]:
    d = proyectos._json(c / "guion.json")
    return [str(s.get("titulo") or "") for s in (d.get("shorts") or [])[antes:]] if isinstance(d, dict) else []


def _sacando(c: Path) -> Path:
    return c / "trabajo" / "claude" / "sacando.json"   # el guion de antes, mientras Claude escribe los shorts


def _devolver_guion(cfg, pid: str, c: Path) -> None:
    """guion.yaml vuelve a ser el de antes de pedir los shorts, con su fecha: lo que ya estaba hecho sigue hecho."""
    d = disco.leer_json(_sacando(c))
    f = c / "guion.yaml"
    disco.escribir(f, d["guion"])
    os.utime(f, ns=(d["fecha"], d["fecha"]))
    guiones.analizar(c, guiones._tema(cfg, pid), cfg)
    _sacando(c).unlink()


def recuperar(cfg) -> None:
    """Al abrir el programa: si se cerró de golpe mientras Claude agregaba shorts, ese video vuelve a estar como antes."""
    for m in (cfg.datos / "videos").glob("*/trabajo/claude/sacando.json"):
        c = m.parents[2]
        try:
            if _tiene_marca(proyectos.leer(cfg, c.name)):   # el guion nuevo ya había quedado bien: se termina en Crear video
                m.unlink()
                continue
            _devolver_guion(cfg, c.name, c)
            anotar(c, "guion", "El programa se cerró mientras sacaba los shorts: dejé el video como estaba.")
        except Exception:   # un video ilegible no impide abrir el programa
            log.exception("no pude devolver el guion de %s", c.name)


def _escribir_shorts(cola, t, c: Path, reg) -> None:
    """Claude agrega los shorts al guion; si algo falla (o se detiene), guion.yaml vuelve a ser el de antes."""
    cfg, pid, f = cola.cfg, t.proyecto, c / "guion.yaml"
    cuantos = t.opciones["cuantos"]
    tema = guiones._tema(cfg, pid)
    avisos = guiones.analizar(c, tema, cfg)["avisos"]
    encargos.guardar_revisado(c, proyectos._json(c / "guion.json") or {})   # lo de antes ya está visto: se revisa lo nuevo
    antes, cuando = f.read_bytes(), f.stat()
    n = len((_g_yaml(c) or {}).get("shorts") or [])
    t.intactos = (antes.decode("utf-8"), cuantos)
    _sacando(c).parent.mkdir(parents=True, exist_ok=True)
    proyectos.escribir_json(_sacando(c), {"guion": t.intactos[0], "fecha": cuando.st_mtime_ns})
    try:
        r = _pedir(cola, t, c, encargos.preparar(cfg, c, _leer(cfg, pid), "sacar_shorts", cuantos=cuantos), "guion", reg)
        y = _g_yaml(c)
        if y and len(y.get("shorts") or []) <= n:   # si no se puede leer, quizá sí los escribió: se corrige abajo
            raise Falla("Claude no escribió ningún short nuevo. Prueba otra vez.")
        a, _ = _corregir_hasta_armar(cola, t, c, _leer(cfg, pid), reg, con_avisos=True, ya_estaban=avisos)
        titulos = _titulos_nuevos(c, n)
        if not titulos:
            raise Falla("Claude no escribió ningún short nuevo. Prueba otra vez.")
        _vivo(t)
        _guardar_claude(cfg, pid, shorts_antes=n)
    except Exception:
        _devolver_guion(cfg, pid, c)
        raise
    _sacando(c).unlink()
    d = r.datos if isinstance(r.datos, dict) else {}
    resumen = str(d.get("resumen") or "").strip()
    cuales = ", ".join(f"«{x}»" for x in titulos)
    anotar(c, "guion", f"Saqué {len(titulos)} {'short nuevo' if len(titulos) == 1 else 'shorts nuevos'} del video: {cuales}."
                       f"{' ' + resumen if resumen else ''}")
    if a["avisos"]:
        anotar(c, "guion", "Quedaron avisos: " + "; ".join(a["avisos"]))


def sacar_shorts(cola, t, c: Path, reg, prog) -> None:
    cfg, pid = cola.cfg, t.proyecto
    escritos = False
    try:
        if motivo := no_se_puede_sacar(cfg, pid, t.opciones["cuantos"]):   # pudo cambiar mientras esperaba su turno
            raise Falla(motivo)
        p = _leer(cfg, pid)
        if p["estado"]["revisar"] != "hecho":   # Claude mira las capturas del largo para escoger los momentos
            _motor(cola, t, c, "revisar", p["estilo"], reg, prog)
        _antes_del_cambio(cfg, pid, c, p)
        _escribir_shorts(cola, t, c, reg)
        escritos = True
        _hasta_el_final(cola, t, c, _leer(cfg, pid), reg, prog)
    except Detenido:
        return
    except Falla as e:
        with cola._lock:
            if t.estado == "corriendo":
                cola._cambiar(t, "error", str(e))
    except claude.LimiteDeUso as e:
        _pausar(cola, t, e.hasta, seguir_sola=escritos, que="los shorts")


# --- rutas ---------------------------------------------------------------------------------------

router = APIRouter()
MAX_PEDIDO = 2000


class Cambio(BaseModel):
    pedido: str = ""
    bloque: str | None = None
    n: int | None = None


@router.post("/api/proyectos/{id}/claude/cambio", status_code=202)
def pedir_cambio(request: Request, id: str, datos: Cambio):
    from app.trabajos import Ocupado
    pedido = " ".join(datos.pedido.split())
    if not pedido:
        return JSONResponse({"mensaje": "Escribe qué quieres cambiar."}, 422)
    if len(pedido) > MAX_PEDIDO:
        return JSONResponse({"mensaje": f"Escribe el cambio en menos de {MAX_PEDIDO} letras."}, 422)
    if datos.bloque is not None and (not re.fullmatch(r"largo|short\d+", datos.bloque) or not datos.n or datos.n < 1):
        return JSONResponse({"mensaje": "Ese plano no existe."}, 422)
    try:
        t = request.app.state.cola.agregar(id, "cambio", {"pedido": pedido, "bloque": datos.bloque,
                                                         "n": datos.n if datos.bloque else None})
    except Ocupado:
        return JSONResponse({"mensaje": "Este video ya tiene un trabajo en marcha."}, 409)
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 422)
    return t.dict()


class Sacar(BaseModel):
    cuantos: int = 1


@router.post("/api/proyectos/{id}/claude/sacar-shorts", status_code=202)
def pedir_shorts(request: Request, id: str, datos: Sacar):
    from app.trabajos import Ocupado
    if datos.cuantos not in (1, 2, 3):
        return JSONResponse({"mensaje": CUANTOS}, 422)
    try:
        return request.app.state.cola.agregar(id, "sacar_shorts", {"cuantos": datos.cuantos}).dict()
    except Ocupado:
        return JSONResponse({"mensaje": "Este video ya tiene un trabajo en marcha."}, 409)
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 409)


@router.get("/api/claude/estimado")
def estimado(request: Request, estilo: str = "", duracion: str = "medio", shorts: int = 2, aleatorio: int = 0, tipo: str = "largo"):
    """Cuánto tardaría un video nuevo con Claude, antes de crearlo."""
    try:
        proyectos.validar_opciones(duracion, shorts)
    except ValueError as e:
        return JSONResponse({"mensaje": str(e)}, 422)
    cfg = request.app.state.cfg
    a, b = proyectos.palabras_de(cfg, estilo, duracion)
    corto = tipo == "short"
    g = estimar.g_aproximado(0, 1) if corto else estimar.g_aproximado(round((a + b) / 2), shorts)
    fases = set(estimar.FASES_AUTO) - ({"miniatura"} if corto else set())
    return {"segundos": sum(s for _, s in estimar.fases_auto(g, fases, bool(aleatorio),
                                                             nivel=cfg.dibujos_calidad, voz=cfg.voz_modelo))}


@router.get("/api/proyectos/{id}/claude")
def lo_que_hizo(request: Request, id: str):
    cfg = request.app.state.cfg
    c = proyectos.carpeta(cfg, id)
    p = proyectos.leer(cfg, id)
    cl = p.get("claude") if isinstance(p.get("claude"), dict) else {}
    u = proyectos._json(_ultimo_cambio_json(c))
    seguir = bool(cl.get("auto") or p.get("aleatorio") or _a_medias(p)) and bool(_pendientes(cfg, p, c))   # quedó a medias
    return {"hecho": hecho(c), "a_mano": proyectos.a_mano(p), "dibujos_claude": cl.get("dibujos") or {},
            "pausa_hasta": cl.get("pausa_hasta"), "ultimo_cambio": u if isinstance(u, dict) else None, "seguir": seguir}
