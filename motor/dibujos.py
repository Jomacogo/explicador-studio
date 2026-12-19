"""Dibujos de un video: se generan varios candidatos, se miran en una hoja, se elige y se les quita el fondo.

guion.json -> dibujos: {nombre: {p, fondo, tipo: suelto|escena, ref: [..], semilla: n}}
Carpetas: trabajo/dibujos/crudo/<nombre>_<semilla>.png  ->  trabajo/dibujos/<nombre>.png + medidas.json
Los nombres «narrador/<pose>» salen de la carpeta narrador/ del estilo y no se vuelven a dibujar.
"""
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np

from . import klein

TAM = {"h": (1600, 912), "v": (912, 1600)}
AIRE = {"h": ", the top third of the image is completely empty", "v": ", tall vertical composition, all the characters and objects are big and stand in the middle of the image, the bottom quarter of the image is only plain empty ground, the top third of the image is completely empty"}
SUELTO = ", the drawing is isolated in the center and completely surrounded by empty background"


def prompt(tema, d, forma="h"):
    vacio = SUELTO if d["tipo"] == "suelto" else AIRE[forma]
    quien = tema["narrador"] + " " if d.get("narrador") else ""
    return f"{quien}{d['p'].strip().rstrip('.')}. {tema['estilo'].format(c=tema['fondos'][d['fondo']], v=vacio)}"


def _huella(p, refs, forma):
    """Lo que hace distinto a un dibujo: prompt, referencias y tamaño. Si cambia, los candidatos viejos no valen."""
    return hashlib.sha1(json.dumps([p, [r.name for r in refs], TAM[forma]]).encode()).hexdigest()[:8]


def _formas(tema, dibujos, formas, refs_dir):
    """[(nombre_final, base, d, forma, prompt, refs, huella)] en el orden del guion."""
    out = []
    for n, d in dibujos.items():
        for f in formas.get(n, {"h"}):
            refs = [refs_dir / f"{r}.png" for r in (d.get("ref") or (tema["ref_narrador"] if d.get("narrador") else tema["ref_defecto"]))]
            p = prompt(tema, d, f)
            out.append((n + ("__v" if f == "v" else ""), n, d, f, p, refs, _huella(p, refs, f)))
    return out


def _trabajos(tema, dibujos, formas, carpeta, semillas, refs_dir, elegidos=None, solo=None):
    """[(nombre_final, prompt, refs, destino_crudo, w, h, semilla)]. Con «elegidos» solo sale la semilla elegida de cada dibujo.

    Con «solo» (nombres finales) salen solo esos, con las «semillas» dadas, sin mirar «elegidos» ni la semilla fija del guion.
    """
    out = []
    for nombre, _, d, f, p, refs, huella in _formas(tema, dibujos, formas, refs_dir):
        if solo:
            if nombre not in solo:
                continue
            ss = semillas
        else:
            ss = [elegidos[nombre]] if nombre in (elegidos or {}) else [d["semilla"]] if d.get("semilla") else semillas
        for s in ss:
            out.append((nombre, p, refs, carpeta / "crudo" / f"{nombre}_{s}_{huella}.png", *TAM[f], s))
    return out


def candidatos(tema, dibujos, formas, carpeta, refs_dir):
    """{nombre_final: [semillas]} de los crudos que ya hay con la huella actual (los de huella vieja no cuentan)."""
    sal = {}
    for nombre, _, _, _, _, _, huella in _formas(tema, dibujos, formas, refs_dir):
        semillas = []
        for f in (carpeta / "crudo").glob(f"{nombre}_*_{huella}.png"):
            medio = f.stem[len(nombre) + 1:-(len(huella) + 1)]
            if medio.isdigit():
                semillas.append(int(medio))
        sal[nombre] = sorted(semillas)
    return sal


def generar(cfg, tema, dibujos, formas, carpeta, refs_dir, semillas=(11, 12), elegidos=None, solo=None):
    (carpeta / "crudo").mkdir(parents=True, exist_ok=True)
    trab = _trabajos(tema, dibujos, formas, carpeta, semillas, refs_dir, elegidos, solo)
    pend = [t for t in trab if not t[3].exists()]
    if pend:
        klein.arrancar(cfg)
        subidas = {}
        for k, (_, p, refs, dst, w, h, s) in enumerate(pend):
            for r in refs:
                if r not in subidas:
                    subidas[r] = klein.subir(cfg, r, f"exp_{tema['nombre']}_{r.name}")
            klein.dibujar(cfg, p, [subidas[r] for r in refs], dst, w, h, s)
            print(f"  imagen {k + 1}/{len(pend)} {dst.stem}", flush=True)
    return trab


def hojas(trab, carpeta, por_hoja=24):
    """Hojas de contactos numeradas para mirarlos TODOS antes de montar (brazos de más, letras, objetos de otra época)."""
    for vieja in carpeta.glob("hoja_*.jpg"):  # las de una tanda anterior confundirían
        vieja.unlink()
    sal = []
    for a in range(0, len(trab), por_hoja):
        celdas = []
        for nombre, _, _, f, w, h, s in trab[a:a + por_hoja]:
            im = cv2.imdecode(np.fromfile(str(f), np.uint8), cv2.IMREAD_COLOR)
            e = min(480 / w, 274 / h)
            im = cv2.resize(im, (round(w * e), round(h * e)), interpolation=cv2.INTER_AREA)
            c = np.full((300, 484, 3), 40, np.uint8)
            c[24:24 + im.shape[0], (484 - im.shape[1]) // 2:(484 - im.shape[1]) // 2 + im.shape[1]] = im
            cv2.putText(c, f"{nombre}  semilla {s}".encode("ascii", "ignore").decode(), (6, 17), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)
            celdas.append(c)
        while len(celdas) % 4:
            celdas.append(np.zeros((300, 484, 3), np.uint8))
        hoja = np.vstack([np.hstack(celdas[k:k + 4]) for k in range(0, len(celdas), 4)])
        dst = carpeta / f"hoja_{a // por_hoja + 1}.jpg"
        dst.write_bytes(cv2.imencode(".jpg", hoja, [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes())
        sal.append(dst)
    return sal


def recortar(origen, destino, entero):
    """Quita el fondo liso. entero=True (escenas) conserva todo el ancho para apoyarlas en el borde del cuadro."""
    im = cv2.imdecode(np.fromfile(str(origen), np.uint8), cv2.IMREAD_COLOR)
    h, w = im.shape[:2]
    im = cv2.resize(im, (w * 5 // 4, h * 5 // 4), interpolation=cv2.INTER_LANCZOS4)  # bordes más limpios
    h, w = im.shape[:2]
    lab = cv2.cvtColor(cv2.GaussianBlur(im, (3, 3), 0), cv2.COLOR_BGR2LAB).astype(np.float32)
    fondo = np.median(lab[2:14].reshape(-1, 3), axis=0)
    cerca = (np.linalg.norm(lab - fondo, axis=2) < 17).astype(np.uint8)
    n, marcas, datos, _ = cv2.connectedComponentsWithStats(cerca, connectivity=4)
    quitar = np.zeros(n, bool)
    quitar[list(set(marcas[0]) | set(marcas[:, 0]) | set(marcas[:, -1]) | set(marcas[-1]))] = True
    quitar |= datos[:, 4] > 40  # huecos cerrados: entre las piernas, entre las cuerdas
    quitar[0] = False
    alfa = cv2.GaussianBlur((~quitar[marcas]).astype(np.float32), (0, 0), 0.9)
    # motas sueltas del fondo que no son dibujo
    nm, mm, dm, _ = cv2.connectedComponentsWithStats((alfa > 0.5).astype(np.uint8), connectivity=8)
    motas = np.zeros(nm, bool)
    motas[1:] = dm[1:, 4] < 30
    alfa[motas[mm]] = 0
    ys, xs = np.where(alfa > 0.5)
    if len(ys) < 500:
        raise RuntimeError(f"{Path(origen).name}: al quitar el fondo no queda dibujo; cambia el fondo o el prompt")
    y0, y1 = max(ys.min() - 6, 0), min(ys.max() + 7, h)
    x0, x1 = (0, w) if entero else (max(xs.min() - 6, 0), min(xs.max() + 7, w))
    sal = np.dstack([im, (alfa * 255).astype(np.uint8)])[y0:y1, x0:x1]
    tmp = Path(destino).with_suffix(".tmp")
    tmp.write_bytes(cv2.imencode(".png", sal)[1].tobytes())
    tmp.replace(destino)
    return {"w": int(x1 - x0), "h": int(y1 - y0), "y": int(y0), "W": w, "H": h, "corte": bool(y1 >= h - 4)}


def elegir(trab, dibujos, carpeta, elegidos):
    """elegidos: {nombre: semilla}. Sin elección, la primera semilla. Devuelve las medidas de cada recorte."""
    med_path = carpeta / "medidas.json"
    med = json.loads(med_path.read_text(encoding="utf-8")) if med_path.exists() else {}
    por = {}
    for t in trab:
        por.setdefault(t[0], {})[t[6]] = t[3]
    for nombre, cand in por.items():
        s = elegidos.get(nombre, next(iter(cand)))
        if s not in cand:
            raise ValueError(f"dibujo «{nombre}»: no existe la semilla {s}; hay {sorted(cand)}")
        dst = carpeta / f"{nombre}.png"
        if med.get(nombre, {}).get("de") != cand[s].name or not dst.exists():
            entero = dibujos[nombre.removesuffix("__v")]["tipo"] == "escena"
            med[nombre] = {**recortar(cand[s], dst, entero), "de": cand[s].name}
    med = {k: v for k, v in med.items() if k in por}
    for k, m in med.items():  # «cortado por la cintura»: va apoyado en el borde aunque el dibujo haya dejado un margen debajo
        m["corte"] = bool(m["corte"] or "cut off at the waist" in dibujos[k.removesuffix("__v")]["p"])
    med_path.write_text(json.dumps(med, ensure_ascii=False, indent=1), encoding="utf-8")
    return med
