"""Material de archivo real (pinturas, grabados, mapas, documentos, fotos antiguas) de Wikimedia Commons.

Solo dominio público, CC0 o CC BY (con crédito). Nada con SA, NC ni ND.

Buscar candidatos (para elegir al escribir el guion; deja una hoja de contactos numerada):
  python -m motor.archivo buscar "Bolívar Pisba" [--n 12] [--hoja hoja.jpg]
Uso en el guion (escena):
  {"t": "...", "archivo": "File:Nombre exacto.jpg", "recorte": [x0, y0, x1, y1], "mov": "der"}
  recorte (opcional) = fracciones 0-1 de la imagen original; mov (opcional) = acercar | alejar | izq | der.
"""
import hashlib
import html
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

import cv2
import numpy as np

API = "https://commons.wikimedia.org/w/api.php"
UA = "ExplicadorStudio/1.0 (https://github.com/Jomacogo/explicador-studio)"
LICENCIAS_OK = re.compile(r"^(public domain|pd\b|pd-|cc0|cc[- ]by[- ]?\d|cc[- ]by$)", re.I)
LICENCIAS_NO = re.compile(r"\b(sa|nc|nd)\b|share|non-?commercial|no ?deriv|copyright|fair use", re.I)


def leer_imagen(ruta):
    """cv2.imread no abre rutas con tildes en Windows (y cv2.imwrite las guarda con el nombre estropeado)."""
    im = cv2.imdecode(np.fromfile(str(ruta), np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError(f"No se pudo leer la imagen: {ruta}")
    return im


def guardar_imagen(ruta, im, calidad=95):
    """Guarda con cualquier nombre y sin dejar archivos a medias si se corta el proceso."""
    ruta = Path(ruta)
    ok, buf = cv2.imencode(ruta.suffix, im, [cv2.IMWRITE_JPEG_QUALITY, calidad])
    if not ok:
        raise ValueError(f"No se pudo guardar la imagen: {ruta}")
    tmp = ruta.with_name(ruta.name + ".tmp")
    tmp.write_bytes(buf.tobytes())
    tmp.replace(ruta)


def _bajar(url, timeout=90):
    """GET con reintentos; Wikimedia responde 429 si se pide rápido o en tamaños no estándar."""
    for intento in range(8):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                datos = r.read()
            time.sleep(1.0)
            return datos
        except Exception as e:
            if intento == 7 or getattr(e, "code", None) in (400, 403, 404, 410):  # reintentar no lo arregla
                raise
            espera = 5 * (intento + 1)
            if getattr(e, "code", None) == 429:  # límite de Wikimedia: respetar Retry-After o esperar más
                try:
                    espera = max(espera, int(e.headers.get("Retry-After", 0)))
                except (TypeError, ValueError):
                    pass
                espera = max(espera, 30 * (intento + 1))
            time.sleep(espera)


def _miniatura(url, ancho):
    """URL de miniatura en un tamaño estándar (20, 40, 60, 120, 250, 330, 500, 960, 1280, 1920, 3840)."""
    url = url.split("?")[0]
    if re.search(r"/\d+px-", url):
        return re.sub(r"/\d+px-", f"/{ancho}px-", url)
    m = re.match(r"(https://upload\.wikimedia\.org/wikipedia/commons)/(\w/\w\w)/(.+)$", url)
    return f"{m[1]}/thumb/{m[2]}/{m[3]}/{ancho}px-{m[3]}" if m else url


def _api(**p):
    p.update(format="json", formatversion="2")
    url = API + "?" + urllib.parse.urlencode(p)
    return json.loads(_bajar(url, 40).decode("utf-8"))  # mismos reintentos y misma espera ante un 429


def _texto(meta, clave):
    v = (meta.get(clave) or {}).get("value", "")
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", str(v)))).strip()


def _licencia_ok(lic):
    lic = lic.strip()
    return bool(lic) and bool(LICENCIAS_OK.search(lic)) and not LICENCIAS_NO.search(lic.replace("CC BY", ""))


def _info(pagina):
    ii = (pagina.get("imageinfo") or [{}])[0]
    meta = ii.get("extmetadata") or {}
    lic = _texto(meta, "LicenseShortName") or _texto(meta, "License")
    return {"archivo": pagina["title"], "ancho": ii.get("width", 0), "alto": ii.get("height", 0),
            "mime": ii.get("mime", ""), "licencia": lic, "autor": _texto(meta, "Artist")[:90],
            "fecha": _texto(meta, "DateTimeOriginal")[:40], "desc": _texto(meta, "ImageDescription")[:160],
            "url": (ii.get("thumburl") or ii.get("url") or "").split("?")[0], "pagina": ii.get("descriptionurl", ""),
            "ok": _licencia_ok(lic)}


def buscar(consulta, n=12, min_lado=700):
    """Candidatos con licencia válida, tamaño suficiente y formato de imagen, en orden de relevancia."""
    d = _api(action="query", generator="search", gsrsearch=f"{consulta} filetype:bitmap", gsrnamespace=6,
             gsrlimit=40, prop="imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=1920)
    paginas = sorted((d.get("query") or {}).get("pages", []), key=lambda p: p.get("index", 0))
    out = []
    for p in paginas:
        c = _info(p)
        if c["ok"] and c["mime"] in ("image/jpeg", "image/png", "image/tiff", "image/webp") \
                and min(c["ancho"], c["alto"]) >= min_lado and c["ancho"] >= 960:  # menos de 960 se baja a 500 px: borrosa
            out.append(c)
        if len(out) >= n:
            break
    return out


def info(archivo):
    if not archivo.startswith("File:"):
        archivo = "File:" + archivo
    d = _api(action="query", titles=archivo, prop="imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=1920)
    p = d["query"]["pages"][0]
    if p.get("missing"):
        raise FileNotFoundError(f"No existe en Commons: {archivo}")
    return _info(p)


ANCHOS_STD = (1920, 1280, 960, 500)


def _url_descarga(c):
    """Siempre una miniatura de tamaño estándar (el mayor que no pase del ancho original, tope 1920).
    Wikimedia limita mucho las descargas del original (429 con espera de 10 min); las miniaturas estándar no.
    Solo si la imagen mide menos de 500 px se pide el original."""
    ancho = next((a for a in ANCHOS_STD if a <= c["ancho"]), None)
    if ancho is None or c["mime"] == "image/tiff":
        return c["url"]
    return _miniatura(c["url"], ancho)


def descargar(archivo, destino):
    """Baja la imagen (máx. 1920 px de ancho, tamaño estándar de Wikimedia) y devuelve su ficha de crédito. Rechaza licencias no válidas."""
    destino = Path(destino)
    ficha_path = destino.with_suffix(".json")
    if destino.exists() and ficha_path.exists():
        return json.loads(ficha_path.read_text(encoding="utf-8"))
    c = info(archivo)
    if not c["ok"]:
        raise ValueError(f"Licencia no permitida ({c['licencia']}): {archivo}")
    datos = _bajar(_url_descarga(c))
    im = cv2.imdecode(np.frombuffer(datos, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        raise ValueError(f"No se pudo leer la imagen: {archivo}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    guardar_imagen(destino, im)
    ficha_path.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding="utf-8")
    return c


def validar_recorte(r, donde=""):
    if len(r) != 4 or not (0 <= r[0] < r[2] <= 1 and 0 <= r[1] < r[3] <= 1):
        raise ValueError(f"recorte {r} no válido en {donde}: son 4 fracciones de 0 a 1, [x0, y0, x1, y1] con x0<x1 e y0<y1")


class FotosApagadas(ValueError):
    """El guion usa fotos de archivo y la persona las apagó en Ajustes: no se baja nada de internet."""

    def __init__(self, planos):
        super().__init__(f"Las fotos de archivo están apagadas en Ajustes. Cambia estos planos o enciéndelas: {', '.join(planos)}.")


def sin_bajar(escena: dict, cache) -> bool:
    """El plano usa una foto de archivo que todavía no está en el PC."""
    if not escena.get("archivo"):
        return False
    f = en_cache(escena["archivo"], cache)
    return not (f.exists() and f.with_suffix(".json").exists())   # la foto y su ficha de crédito


def comprobar(escenas, cache, fotos: bool = True, nombres=None):
    """Antes de sintetizar la voz: que cada imagen de archivo exista, tenga licencia válida y un recorte correcto.
    Así un error de escritura sale en segundos y no a los 45 minutos. Deja las imágenes en la caché.
    Con `fotos=False` no baja ninguna: si falta alguna por bajar, nombra sus planos (`nombres`, o su número)."""
    nombres = nombres or [str(k) for k in range(1, len(escenas) + 1)]
    if not fotos and (con := [n for n, es in zip(nombres, escenas) if sin_bajar(es, cache)]):
        raise FotosApagadas(con)
    for es in escenas:
        if es.get("archivo"):
            if es.get("recorte"):
                validar_recorte(es["recorte"], es["archivo"])
            descargar(es["archivo"], en_cache(es["archivo"], cache))


def encuadrar(origen, destino, W, H, recorte=None):
    """Prepara la imagen de archivo para una escena W×H.
    - Si la proporción se parece a la del cuadro: la llena (recorte centrado).
    - Si es mucho más ancha (p. ej. un cuadro de batalla en un short vertical): se guarda ancha para que
      el render la recorra con un paneo; alto = H.
    - Si no: la imagen completa sobre un fondo de ella misma desenfocado y oscurecido.
    Devuelve el movimiento sugerido (None o "recorrer")."""
    im = leer_imagen(origen)
    if recorte:
        validar_recorte(recorte, origen)
        h, w = im.shape[:2]
        x0, y0, x1, y1 = recorte
        im = im[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    h, w = im.shape[:2]
    ar, AR = w / h, W / H
    if 0.8 <= ar / AR <= 1.25:
        e = max(W / w, H / h)
        im = cv2.resize(im, (round(w * e), round(h * e)), interpolation=cv2.INTER_LANCZOS4)
        y0, x0 = (im.shape[0] - H) // 2, (im.shape[1] - W) // 2
        guardar_imagen(destino, im[y0:y0 + H, x0:x0 + W])
        return None
    if ar / AR > 1.6 and H > W:
        e = H / h
        guardar_imagen(destino, cv2.resize(im, (round(w * e), H), interpolation=cv2.INTER_LANCZOS4))
        return "recorrer"
    e_fondo = max(W / w, H / h)
    fondo = cv2.resize(im, (round(w * e_fondo), round(h * e_fondo)), interpolation=cv2.INTER_AREA)
    y0, x0 = (fondo.shape[0] - H) // 2, (fondo.shape[1] - W) // 2
    fondo = cv2.GaussianBlur(fondo[y0:y0 + H, x0:x0 + W], (0, 0), sigmaX=W / 40)
    fondo = (fondo * 0.45).astype(np.uint8)
    e = min(W / w, H / h) * 0.94
    fg = cv2.resize(im, (round(w * e), round(h * e)), interpolation=cv2.INTER_LANCZOS4)
    y0, x0 = (H - fg.shape[0]) // 2, (W - fg.shape[1]) // 2
    sombra = np.zeros_like(fondo)
    cv2.rectangle(sombra, (x0 + 6, y0 + 10), (x0 + fg.shape[1] + 6, y0 + fg.shape[0] + 10), (255, 255, 255), -1)
    sombra = cv2.GaussianBlur(sombra, (0, 0), sigmaX=14).astype(np.float32) / 255 * 0.6
    fondo = (fondo.astype(np.float32) * (1 - sombra)).astype(np.uint8)
    fondo[y0:y0 + fg.shape[0], x0:x0 + fg.shape[1]] = fg
    guardar_imagen(destino, fondo)
    return None


def en_cache(archivo, cache):
    """Nombre legible sin tildes + huella del nombre completo: dos archivos distintos nunca comparten entrada."""
    titulo = re.sub(r"[\s_]+", " ", archivo.removeprefix("File:")).strip()
    huella = hashlib.sha1(unicodedata.normalize("NFC", titulo).encode("utf-8")).hexdigest()[:10]
    ascii_ = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode()
    return Path(cache) / f"{re.sub(r'[^A-Za-z0-9-]+', '_', ascii_.rsplit('.', 1)[0])[:70].strip('_')}_{huella}.jpg"


def imagen_escena(es, carpeta, i, w, h, cache, pref="img"):
    """Escena con "archivo": la baja (con caché compartida) y la encuadra para el video.
    Devuelve (ruta, movimiento): el de la escena ("mov") o el sugerido por encuadrar."""
    W, H = (1920, 1080) if w >= h else (1080, 1920)
    src = en_cache(es["archivo"], cache)
    descargar(es["archivo"], src)
    dst = Path(carpeta) / f"{pref}{i:03d}_archivo.jpg"
    marca = dst.with_suffix(".json")
    clave = {"archivo": es["archivo"], "recorte": es.get("recorte"), "W": W, "H": H}
    previo = json.loads(marca.read_text(encoding="utf-8")) if marca.exists() else None
    if dst.exists() and previo and previo["clave"] == clave:
        mov = previo["mov"]
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        mov = encuadrar(src, dst, W, H, es.get("recorte"))
        marca.write_text(json.dumps({"clave": clave, "mov": mov}, ensure_ascii=False), encoding="utf-8")
    return dst, es.get("mov") or mov


def fichas(escenas, cache):
    """Fichas de crédito de las escenas con material de archivo (en orden, sin repetir)."""
    return [descargar(es["archivo"], en_cache(es["archivo"], cache)) for es in escenas if es.get("archivo")]


def con_creditos(descripcion, escenas, cache, limite=4900):
    """Añade los créditos de archivo a una descripción sin pasar el límite de YouTube (5000 BYTES: una tilde son 2).
    Los CC BY son obligatorios: van primero y nunca se quitan. Si no caben, se avisa con un error."""
    recortadas = {es["archivo"].replace("_", " ") for es in escenas if es.get("archivo") and es.get("recorte")}
    obligados, resto = creditos(fichas(escenas, cache), recortadas)
    if not obligados and not resto:
        return descripcion
    def texto(partes):
        return "\n\nImágenes de archivo (Wikimedia Commons): " + "; ".join(partes) + "." if partes else ""
    def cabe(partes):
        return len((descripcion + texto(partes)).encode("utf-8")) <= limite
    if not cabe(obligados):
        raise ValueError("La descripción es tan larga que no caben los créditos obligatorios (CC BY): acórtala")
    quedan = list(resto)
    while quedan and not cabe(obligados + quedan):
        quedan.pop()
    if len(quedan) < len(resto):
        print(f"  AVISO: {len(resto) - len(quedan)} créditos de dominio público no caben en la descripción", flush=True)
    return descripcion + texto(obligados + quedan)


def creditos(fichas, recortadas=()):
    """(obligatorios CC BY, resto) para la descripción del video. CC BY pide autor, enlace a la licencia y decir si se modificó."""
    vistos, obligados, resto = set(), [], []
    for c in fichas:
        if c["archivo"] in vistos:
            continue
        vistos.add(c["archivo"])
        nombre = re.sub(r"\.(jpe?g|png|tiff?)$", "", c["archivo"].removeprefix("File:"), flags=re.I)
        autor = re.sub(r"\s*\(.*?\)", "", c["autor"]).strip()
        autor = re.sub(r"^(.{4,}?)\1$", r"\1", autor)  # Commons a veces lo trae repetido: «Unknown authorUnknown author»
        if not autor or re.match(r"(unknown|anonymous)", autor, re.I):
            autor = "autor desconocido"
        by = re.match(r"cc[- ]by(?:[- ](\d\.\d))?", c["licencia"], re.I)
        if by:
            enlace = f"https://creativecommons.org/licenses/by/{by[1] or '4.0'}/"
            rec = ", recortada" if c["archivo"].replace("_", " ") in recortadas else ""
            obligados.append(f"«{nombre[:70]}», {autor[:70]} ({c['licencia']}{rec}, {enlace} )")
        else:
            resto.append(f"«{nombre[:70]}», {autor[:50]} ({c['licencia']})")
    return obligados, resto


def hoja_contactos(cands, salida, lado=330):
    """Miniaturas numeradas para elegir a simple vista."""
    tiles = []
    for k, c in enumerate(cands):
        try:
            im = cv2.imdecode(np.frombuffer(_bajar(_miniatura(c["url"], 330), 60), np.uint8), cv2.IMREAD_COLOR)
            assert im is not None
        except Exception:
            im = np.zeros((lado, lado, 3), np.uint8)
        e = lado / max(im.shape[:2])
        im = cv2.resize(im, (max(1, round(im.shape[1] * e)), max(1, round(im.shape[0] * e))))
        t = np.full((lado + 30, lado, 3), 30, np.uint8)
        y0, x0 = (lado - im.shape[0]) // 2, (lado - im.shape[1]) // 2
        t[y0:y0 + im.shape[0], x0:x0 + im.shape[1]] = im
        cv2.putText(t, f"{k}  {c['ancho']}x{c['alto']}", (6, lado + 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    (255, 255, 255), 1, cv2.LINE_AA)
        tiles.append(t)
    while len(tiles) % 4:
        tiles.append(np.full_like(tiles[0], 30))
    filas = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
    guardar_imagen(salida, np.vstack(filas))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) >= 3 and sys.argv[1] == "buscar":
        args = sys.argv[2:]
        n = int(args[args.index("--n") + 1]) if "--n" in args else 12
        hoja = args[args.index("--hoja") + 1] if "--hoja" in args else None
        cands = buscar(args[0], n=n)
        for k, c in enumerate(cands):
            print(f"[{k}] {c['archivo']}\n     {c['ancho']}x{c['alto']} · {c['licencia']} · {c['autor'][:60]} · "
                  f"{c['fecha']}\n     {c['desc'][:140]}")
        if hoja and cands:
            hoja_contactos(cands, hoja)
            print("hoja:", hoja)
    else:
        print(__doc__)
