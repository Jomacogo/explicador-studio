"""Miniaturas dibujadas con FLUX.2 klein y compuestas con texto grande. Dos plantillas:

«pegatinas» (guion -> miniatura):
  texto: ["7.000", "VS 80.000"]   2 líneas cortas (la cifra en amarillo)
  acento: "LA ÚLTIMA NOCHE"       franja roja opcional
  fondo: "prompt del fondo"       sin personajes: mapa, monumento, paisaje
  personajes: ["prompt", ...]     1–3 personajes grandes abajo a la derecha, con borde blanco
«palabra»:
  etiqueta: "DEBÍA MILLONES"      recuadro chico arriba
  palabra: "CICERÓN"              UNA palabra gigante dorada
  fondo (o prompt): "..."         ilustración sobre negro, abajo
Las dos: variantes (3) y principal (1, la que queda como miniatura.png).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from scipy import ndimage

from . import klein
from .config import Config

W, H = 1280, 720
PJ = (", single character, full body standing, facing the viewer, big round head, cute chibi proportions, "
      "big friendly eyes, "
      "isolated on a plain pure white background, nothing else in the image")
FONDO = (", no people, no characters, wide establishing shot, bright warm colors, simple shapes, "
         "large calm area in the upper left")
PALABRA = ", wide horizontal composition, everything in one row"


# ---------------------------------------------------------------- pegatinas
def _recortar(png: Path) -> Image.Image:
    """Quita el fondo blanco conectado al borde y devuelve RGBA recortado al personaje."""
    im = Image.open(png).convert("RGB")
    a = np.asarray(im).astype(int)
    borde_px = np.concatenate([a[:4].reshape(-1, 3), a[-4:].reshape(-1, 3), a[:, :4].reshape(-1, 3),
                               a[:, -4:].reshape(-1, 3)])
    ref = np.median(borde_px, axis=0)
    # el fondo suele ser un gris claro con degradado: distancia al color del borde + poca saturación
    dist = np.abs(a - ref).max(axis=2)
    gris = (a.max(axis=2) - a.min(axis=2) < 22) & (a.min(axis=2) > ref.min() - 45)
    blanco = (dist < 40) | gris
    lab, _ = ndimage.label(blanco)
    borde = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
    fondo = np.isin(lab, list(borde))
    fondo = ndimage.binary_opening(fondo, iterations=1)
    masc = ~fondo
    lab2, n = ndimage.label(masc)  # quedarse con la mancha más grande (el personaje)
    if n > 1:
        tam = ndimage.sum(masc, lab2, range(1, n + 1))
        masc = lab2 == (int(np.argmax(tam)) + 1)
    masc = ndimage.binary_fill_holes(masc)
    rgba = np.dstack([np.asarray(im), (masc * 255).astype(np.uint8)])
    out = Image.fromarray(rgba, "RGBA")
    return out.crop(out.getbbox())


def _pegatina(pj: Image.Image, alto: int) -> Image.Image:
    """Escala el personaje, le pone borde blanco grueso, contorno oscuro fino y sombra."""
    pj = pj.resize((int(pj.width * alto / pj.height), alto), Image.LANCZOS)
    pad = 40
    lienzo = Image.new("RGBA", (pj.width + 2 * pad, pj.height + 2 * pad), (0, 0, 0, 0))
    lienzo.alpha_composite(pj, (pad, pad))
    a = np.asarray(lienzo.split()[3]) > 128
    blanco = ndimage.binary_dilation(a, iterations=12)
    oscuro = ndimage.binary_dilation(blanco, iterations=3)
    capa = Image.new("RGBA", lienzo.size, (0, 0, 0, 0))
    sombra = Image.fromarray((oscuro * 110).astype(np.uint8)).filter(ImageFilter.GaussianBlur(10))
    capa.paste((0, 0, 0, 255), (14, 14), sombra)
    capa.paste((25, 25, 35, 255), (0, 0), Image.fromarray((oscuro * 255).astype(np.uint8)))
    capa.paste((255, 255, 255, 255), (0, 0), Image.fromarray((blanco * 255).astype(np.uint8)))
    capa.alpha_composite(lienzo)
    return capa


def _texto(im, xy, txt, f, relleno, grosor):
    x, y = xy
    sombra = Image.new("RGBA", im.size, (0, 0, 0, 0))
    ImageDraw.Draw(sombra).text((x + 8, y + 10), txt, font=f, fill=(0, 0, 0, 150), stroke_width=grosor,
                                stroke_fill=(0, 0, 0, 150))
    im.alpha_composite(sombra.filter(ImageFilter.GaussianBlur(5)))
    ImageDraw.Draw(im).text((x, y), txt, font=f, fill=relleno, stroke_width=grosor, stroke_fill=(30, 22, 18, 255))


def componer_pegatinas(fondo: Path, personajes: list[Path], m: dict, salida: Path, fuente: Path) -> Path:
    im = Image.open(fondo).convert("RGB")
    mg = int(im.width * 0.025)  # quita bordes oscuros que a veces deja el generador
    im = im.crop((mg, mg, im.width - mg, im.height - mg)).resize((W, H), Image.LANCZOS)
    im = ImageEnhance.Color(im).enhance(1.15).convert("RGBA")
    # personajes: grandes, abajo a la derecha, ligeramente solapados y cortados por el borde inferior
    pjs = [_recortar(p) for p in personajes]
    n = len(pjs)
    alto = int(H * (0.86 if n == 1 else 0.74 if n == 2 else 0.64))
    stickers = [_pegatina(p, alto) for p in pjs]
    x = W + 10
    for k, st in reversed(list(enumerate(stickers))):
        x -= int(st.width * (0.80 if k < n - 1 else 0.92))
        y = H - st.height + int(alto * 0.10) + (k % 2) * 18
        im.alpha_composite(st, (max(x, int(W * 0.30)), y))
    lineas = [l.upper() for l in m["texto"]]
    ancho_max = W * (0.58 if n else 0.9)
    tam = 200
    while True:
        f = ImageFont.truetype(str(fuente), tam)
        if max(f.getbbox(l)[2] for l in lineas) <= ancho_max or tam <= 70:
            break
        tam -= 4
    x0, y0, paso = 44, 26, tam * 0.98
    cols = [(255, 255, 255, 255), (255, 206, 30, 255)]
    for i, l in enumerate(lineas):
        col = cols[1] if (i == len(lineas) - 1 and len(lineas) > 1) else cols[0]
        if i == 0 and len(lineas) > 1 and any(ch.isdigit() for ch in l):
            col = cols[1]  # el número siempre en amarillo
        if i > 0 and any(ch.isdigit() for ch in lineas[0]):
            col = cols[0]
        _texto(im, (x0, y0 + i * paso), l, f, col, max(8, tam // 10))
    acento = m.get("acento", "").upper()
    if acento:
        fa = ImageFont.truetype(str(fuente), int(tam * 0.42))
        aw = fa.getbbox(acento)[2]
        ah = int(tam * 0.58)
        by = y0 + paso * len(lineas) + tam * 0.10
        caja = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(caja)
        d.rounded_rectangle((x0 + 6, by + 8, x0 + aw + 46, by + ah + 8), 12, fill=(0, 0, 0, 150))
        d.rounded_rectangle((x0, by, x0 + aw + 40, by + ah), 12, fill=(214, 30, 36, 255),
                            outline=(255, 255, 255, 255), width=5)
        d.text((x0 + 20, by + (ah - tam * 0.42) / 2 - tam * 0.04), acento, font=fa, fill=(255, 255, 255, 255))
        im.alpha_composite(caja.rotate(2, center=(x0, by), resample=Image.BICUBIC))
    Path(salida).parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(salida, optimize=True)
    return Path(salida)


# ---------------------------------------------------------------- palabra
def _rgb(hexa: str) -> np.ndarray:
    h = hexa.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], np.float32)


def componer_palabra(fondo: Path, m: dict, salida: Path, fuente: Path, colores: dict,
                     fuente_etiqueta: Path | None = None) -> Path:
    """Etiqueta chica en recuadro + UNA palabra gigante dorada + ilustración abajo."""
    il = Image.open(fondo).convert("RGB")
    im = Image.new("RGBA", (W, H), (8, 8, 10, 255))
    il = il.resize((W, int(W * il.height / il.width)), Image.LANCZOS)
    il = ImageEnhance.Contrast(ImageEnhance.Color(il).enhance(1.2)).enhance(1.15)
    ramp = np.clip(np.linspace(0, 1, il.size[1]) / 0.3, 0, 1)[:, None] * np.ones((1, il.size[0]))
    il = il.convert("RGBA")
    il.putalpha(Image.fromarray((ramp * 255).astype(np.uint8)))
    im.alpha_composite(il, (0, H - il.size[1]))
    et = m.get("etiqueta", "")
    if et:
        fe = ImageFont.truetype(str(fuente_etiqueta or fuente), 58)
        bw = fe.getbbox(et)[2]
        bx = (W - bw) / 2 - 28
        crema = tuple(int(v) for v in _rgb(colores.get("crema", "#f0e6cd"))) + (255,)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle((bx, 26, bx + bw + 56, 26 + 84), 12, fill=crema)
        d.text((bx + 28, 26 + 10), et, font=fe, fill=(12, 12, 12, 255))
    pal = m["palabra"]
    tam = 300
    while True:
        f = ImageFont.truetype(str(fuente), tam)
        bb = f.getbbox(pal)
        if (bb[2] - bb[0] <= W * 0.92 and bb[3] - bb[1] <= 225) or tam <= 90:
            break
        tam -= 6
    x0 = (W - (bb[2] - bb[0])) / 2 - bb[0]
    y0 = 132 - bb[1] + (225 - (bb[3] - bb[1])) / 2
    texto = Image.new("L", (W, H), 0)
    ImageDraw.Draw(texto).text((x0, y0), pal, font=f, fill=255)
    glow = texto.filter(ImageFilter.GaussianBlur(26)).point(lambda v: int(v * 0.55))
    im.alpha_composite(Image.merge("RGBA", (*Image.new("RGB", (W, H), (255, 160, 40)).split(), glow)))
    borde = texto.filter(ImageFilter.MaxFilter(13))
    im.alpha_composite(Image.merge("RGBA", (*Image.new("RGB", (W, H), (0, 0, 0)).split(), borde)))
    y1, y2 = int(y0 + bb[1]), int(y0 + bb[3])
    medio = _rgb(colores.get("oro", "#eebe5a"))
    claro, oscuro = medio + (255 - medio) * 0.7, medio * 0.66
    oro = np.zeros((H, W, 3), np.float32)
    for yy in range(max(0, y1 - 5), min(H, y2 + 5)):
        u = np.clip((yy - y1) / max(y2 - y1, 1), 0, 1)
        oro[yy] = claro + (medio - claro) * (u / 0.5) if u < 0.5 else medio + (oscuro - medio) * ((u - 0.5) / 0.5)
    im.alpha_composite(Image.merge("RGBA", (*Image.fromarray(oro.astype(np.uint8)).split(), texto)))
    Path(salida).parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(salida, optimize=True)
    return Path(salida)


# ---------------------------------------------------------------- dibujar y componer
def _estilo(tema: dict, color: str | None) -> str:
    """Frase de estilo del tema. Sin color, se quita la frase del fondo liso (el fondo de la miniatura es un paisaje)."""
    e = tema["estilo"]
    if color is None:
        e = " ".join(s for s in re.split(r"(?<=\.)\s+", e) if "{c}" not in s)
    return e.replace("{c}", color or "").replace("{v}", "")


def _trabajo(t: Path, nombre: str, prompt: str, refs: list[Path], w: int, h: int, semilla: int):
    huella = hashlib.sha1(json.dumps([prompt, [r.name for r in refs], w, h]).encode()).hexdigest()[:8]
    return {"p": prompt, "refs": refs, "w": w, "h": h, "s": semilla, "destino": t / f"{nombre}_{huella}.png"}


def miniatura(m: dict, carpeta: Path, estilo_dir: Path, tema: dict, cfg: Config) -> list[Path]:
    carpeta, estilo_dir = Path(carpeta), Path(estilo_dir)
    t = carpeta / "trabajo" / "mini"
    t.mkdir(parents=True, exist_ok=True)
    conf = tema.get("miniatura") or {}
    fonts = estilo_dir / "fonts"
    fuente = fonts / conf.get("fuente", tema["fuente_archivo"])
    nv = int(m.get("variantes", 3))
    palabra = bool(m.get("palabra"))
    fondos, pjs = [], []
    if palabra:  # ilustración dorada sobre negro: sin las referencias del dibujo del estilo
        p = "pure black background, " + (m.get("fondo") or m["prompt"]).strip().rstrip(".") + PALABRA
        fondos = [_trabajo(t, f"fondo{v}", p, [], 1536, 640, 500 + v) for v in range(nv)]
    else:
        refs = [estilo_dir / "estilo" / f"{r}.png" for r in tema["ref_defecto"]]
        pf = m["fondo"].strip().rstrip(".") + FONDO + ". " + _estilo(tema, None)
        fondos = [_trabajo(t, f"fondo{v}", pf, refs, 1344, 768, 500 + v) for v in range(nv)]
        for v in range(nv):
            pjs.append([_trabajo(t, f"pj{v}_{k}", p.strip().rstrip(".") + PJ + ". " + _estilo(tema, "pure white"),
                                 refs, 832, 1216, 900 + 10 * v + k) for k, p in enumerate(m.get("personajes", []))])
    pend = [x for x in fondos + [y for g in pjs for y in g] if not x["destino"].exists()]
    if pend:
        klein.arrancar(cfg)
        subidas = {}
        for k, x in enumerate(pend):
            for r in x["refs"]:
                if r not in subidas:
                    subidas[r] = klein.subir(cfg, r, f"exp_{tema['nombre']}_{r.name}")
            klein.dibujar(cfg, x["p"], [subidas[r] for r in x["refs"]], x["destino"], x["w"], x["h"], x["s"])
            print(f"  miniatura {k + 1}/{len(pend)}", flush=True)
    principal = min(max(int(m.get("principal", 1)), 1), nv) - 1
    salidas = []
    for v in [principal] + [v for v in range(nv) if v != principal]:
        destino = carpeta / ("miniatura.png" if v == principal else f"miniatura_v{v + 1}.png")
        if palabra:
            salidas.append(componer_palabra(fondos[v]["destino"], m, destino, fuente, tema.get("colores", {}),
                                            fonts / conf.get("fuente_etiqueta", fuente.name)))
        else:
            salidas.append(componer_pegatinas(fondos[v]["destino"], [x["destino"] for x in pjs[v]], m, destino, fuente))
    return salidas
