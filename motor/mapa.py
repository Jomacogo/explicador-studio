"""Mapas con costas reales (Natural Earth 1:50m, dominio público) convertidos en trazos SVG para el montaje."""
import json
import math
from functools import lru_cache
from pathlib import Path

from shapely.geometry import LineString, MultiPolygon, Polygon, box, shape
from shapely.ops import unary_union

AQUI = Path(__file__).resolve().parent / "mapas"


@lru_cache(None)
def _capa(nombre):
    d = json.loads((AQUI / f"ne_50m_{nombre}.geojson").read_text(encoding="utf-8"))
    out = []
    for f in d["features"]:
        if f["geometry"]:
            g = shape(f["geometry"])
            out.append((f["properties"], g if g.is_valid else g.buffer(0)))
    return out


def pais(nombre):
    n = nombre.strip().lower()
    for p, g in _capa("admin_0_countries"):
        if n in {str(p.get(k, "")).lower() for k in ("NAME_ES", "NAME", "NAME_EN", "ADMIN", "ADM0_A3", "ISO_A2")}:
            return g
    raise ValueError(f"país no encontrado en el mapa: «{nombre}» (vale el nombre en español o en inglés)")


def trazos(m, W, H):
    """m: {centro: [lon, lat], ancho: grados de longitud que se ven, zonas: [{paises|poligono}], rios, fronteras}.
    Devuelve rutas SVG en píxeles del cuadro (con margen para mover la cámara) y la escala para situar puntos."""
    lon0, lat0 = m["centro"]
    c = math.cos(math.radians(lat0))
    kx = W / m["ancho"]
    ky = kx / c
    mx, my = m["ancho"] * 1.1, H / ky * 1.1  # ventana el doble de grande que el cuadro
    vent = box(lon0 - mx, max(lat0 - my, -85), lon0 + mx, min(lat0 + my, 85))
    px = lambda x, y: (round((x - lon0) * kx + W / 2, 1), round((lat0 - y) * ky + H / 2, 1))
    tol = 1.6 / kx

    def ruta(g, area_min=60, cerrar=True):
        g = g.intersection(vent).simplify(tol)
        polis = [q for q in getattr(g, "geoms", [g]) if not q.is_empty]
        d = ""
        for q in polis:
            if isinstance(q, Polygon):
                if q.area * kx * ky < area_min:
                    continue
                for anillo in [q.exterior, *[r for r in q.interiors if Polygon(r).area * kx * ky > area_min]]:
                    d += "M" + "L".join("%g,%g" % px(x, y) for x, y in anillo.coords[:-1]) + "Z"
            elif isinstance(q, LineString) and q.length * kx > 25:
                d += "M" + "L".join("%g,%g" % px(x, y) for x, y in q.coords)
            elif isinstance(q, MultiPolygon):
                d += ruta(q, area_min)
        return d

    tierra = unary_union([g for _, g in _capa("land") if g.intersects(vent)])
    tierra = tierra.intersection(vent)
    sal = {"tierra": ruta(tierra), "lagos": ruta(unary_union([g for _, g in _capa("lakes") if g.intersects(vent)] or [Polygon()]), 150),
           "lon0": lon0, "lat0": lat0, "kx": kx, "ky": ky, "zonas": []}
    if m.get("rios"):
        sal["rios"] = ruta(unary_union([g for _, g in _capa("rivers_lake_centerlines") if g.intersects(vent)]))
    if m.get("fronteras"):
        sal["fronteras"] = "".join(ruta(g) for _, g in _capa("admin_0_countries") if g.intersects(vent))
    for z in m.get("zonas", []):
        g = unary_union([pais(n) for n in z["paises"]]) if z.get("paises") else Polygon(z["poligono"]).buffer(0)
        if not z.get("paises"):
            r = m["ancho"] * 0.012
            g = g.buffer(r).buffer(-2 * r).buffer(r)  # bordes redondeados, como pintado a mano
        sal["zonas"].append(ruta(g.intersection(tierra)))
    return sal


if __name__ == "__main__":
    import sys
    t = trazos({"centro": [20, 41], "ancho": 45, "zonas": [{"paises": ["Italia", "Grecia"]}, {"poligono": [[26, 40], [36, 42], [36, 36], [28, 36]]}], "rios": True}, 1920, 1080)
    print({k: (len(v) if isinstance(v, str) else v if not isinstance(v, list) else [len(x) for x in v]) for k, v in t.items()})
