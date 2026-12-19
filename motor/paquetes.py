"""Paquetes de publicación (título, descripción con capítulos y créditos, etiquetas) del largo y de cada short.

Los marcadores {URL:carpeta} y {LARGO} se dejan tal cual: los resuelve la subida a YouTube.
"""
import json
import re
from pathlib import Path

from . import archivo


def limpio(titulo):
    """Título usable como nombre de archivo en Windows, Mac y Linux."""
    return re.sub(r'[<>:"/\\|?*]', "", titulo).strip()[:120]


def _capitulos(escenas, timeline):
    caps = []
    for es, t in zip(escenas, timeline):
        if es.get("cap"):
            s = 0 if not caps else int(t["s"])
            caps.append(f"{s // 60:02d}:{s % 60:02d} {es['cap']}")
    return "\n".join(caps)


def paquetes(g, carpeta, largo, timeline, cache):
    """Escribe paquete_largo.json y paquete_shortN.json en `carpeta`; devuelve sus rutas.
    Con `largo=None` (un video que es solo un short), solo el del short."""
    carpeta = Path(carpeta)
    hechos = [] if largo is None else [_del_largo(g, carpeta, largo, timeline, cache)]
    for si, s in enumerate(g.get("shorts", [])):
        ps = {"archivo": f"short{si + 1}.mp4", "titulo": s["titulo"],
              "descripcion": archivo.con_creditos(s["descripcion"], s["escenas"], cache),
              "etiquetas": s.get("etiquetas", g["etiquetas"][:10]), "categoria": "27"}
        if s.get("publicar_en"):
            ps["publicar_en"] = s["publicar_en"]
        if s.get("lista") or g.get("lista"):  # cada short puede ir a su propia lista
            ps["lista"] = s.get("lista") or g["lista"]
        if g.get("sintetico"):
            ps["sintetico"] = True
        f = carpeta / f"paquete_short{si + 1}.json"
        f.write_text(json.dumps(ps, ensure_ascii=False, indent=2), encoding="utf-8")
        hechos.append(f)
    return hechos


def _del_largo(g, carpeta, largo, timeline, cache):
    desc = g["descripcion"]
    if "{CAPITULOS}" in desc:
        desc = desc.replace("{CAPITULOS}", _capitulos(g["escenas"], timeline))
    desc = archivo.con_creditos(desc, g["escenas"], cache)
    pk = {"archivo": Path(largo).name, "titulo": g["titulo"], "descripcion": desc,
          "etiquetas": g["etiquetas"], "miniatura": "miniatura.png", "categoria": "27"}
    for k in ("publicar_en", "lista"):
        if g.get(k):
            pk[k] = g[k]
    if g.get("sintetico"):
        pk["sintetico"] = True
    f = carpeta / "paquete_largo.json"
    f.write_text(json.dumps(pk, ensure_ascii=False, indent=2), encoding="utf-8")
    return f
