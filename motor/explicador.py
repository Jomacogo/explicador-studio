"""Motor «explicador»: dibujos del modelo local + texto, cifras, mapas y movimiento por código + voz por párrafos.

Pasos: dibujos → voz → revisar → largo · shorts · miniatura · paquetes (preparar = dibujos, miniatura y voz;
todo = lo que falte, en orden).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from motores import perfiles

from . import archivo, dibujos, guion, klein, mapa, miniatura, paquetes, sonido, voz
from .config import Config
from .estilo import leer_tema
from .montaje.render import FaltaComponente

FPS = 30
RAIZ = Path(__file__).resolve().parent.parent
PASOS = ("dibujos", "voz", "revisar", "largo", "shorts", "miniatura", "paquetes", "preparar", "todo")


def cortes_trozos(n: int, procesos: int) -> list[int]:
    """Límites de los trozos del video que se montan a la vez (cada uno es un Chromium)."""
    np_ = 1 if n < 900 else max(1, procesos)
    return [round(n * k / np_) for k in range(np_ + 1)]


class Motor:
    def __init__(self, estilo_dir: Path, g: dict, carpeta: Path, cfg: Config):
        self.estilo_dir, self.g, self.cfg = Path(estilo_dir).resolve(), g, cfg
        self.carpeta = Path(carpeta).resolve()
        self.tema = leer_tema(self.estilo_dir)
        self.w = self.carpeta / "trabajo"
        self.dib = self.w / "dibujos"
        self.dib.mkdir(parents=True, exist_ok=True)
        self.cache = cfg.datos / "cache" / "commons"
        self._med = None
        self._voz = None

    @property
    def la_voz(self) -> voz.Voz:
        if self._voz is None:
            self._voz = voz.resolver_voz(self.tema["voz"], self.estilo_dir, self.cfg)
        return self._voz

    def _voz_de(self, w: Path) -> voz.Voz:
        """La voz de un bloque. Un video conserva el modelo con que se grabó aunque después se elija otro en Ajustes:
        agregarle un short o volver a montarlo no regraba lo terminado, y lo nuevo suena igual que el resto."""
        idioma = self.tema.get("idioma", "es")
        suyo = voz.modelo_grabado(w / "voz", self.la_voz, idioma)
        if suyo and self._al_dia(w):
            return replace(self.la_voz, modelo=suyo)
        suyo = suyo or next((m for _, x, _ in self._bloques() if (m := voz.modelo_grabado(x / "voz", self.la_voz, idioma))), None)
        if suyo and not perfiles.faltan_voz(replace(self.cfg, voz_modelo=suyo)):
            return replace(self.la_voz, modelo=suyo)
        return self.la_voz

    def _al_dia(self, w: Path) -> bool:
        """¿La voz grabada de ese bloque dice lo mismo que el guion de ahora?"""
        b = next(b for b, x, _ in self._bloques() if x == w)
        try:
            return [e["t"] for e in json.loads((w / "voz" / "timeline.json").read_text(encoding="utf-8"))] == [e["t"] for e in b["escenas"]]
        except (OSError, ValueError):
            return False

    def _tl(self, b: dict, w: Path, ritmo: str) -> list[dict]:
        return voz.voz_parrafos(b["escenas"], w / "voz", self._voz_de(w), self.cfg, ritmo,
                                self.tema.get("ritmo_voz", {}).get(ritmo), self.tema.get("idioma", "es"))

    # ------------------------------------------------------------ dibujos
    def _elegidos(self) -> dict:
        f = self.carpeta / "elegidos.json"  # {"nombre": semilla}; se escribe después de mirar las hojas
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}

    def dibujar(self, semillas=None, solo=None):
        """Los ya elegidos no se repiten. Del resto, un candidato por semilla (sin semillas: la 11).

        Con «solo» (nombres finales, p. ej. «casa__v») se piden otros candidatos de esos dibujos y nada más."""
        formas = {k: set(v) for k, v in self.g["formas"].items()}
        trab = dibujos.generar(self.cfg, self.tema, self.g["dibujos"], formas, self.dib, self.estilo_dir / "estilo",
                               semillas or (11,), self._elegidos(), solo=set(solo) if solo else None)
        self._med = None
        return trab

    def medidas(self) -> dict:
        """Medidas y ruta de todo lo que se puede poner en pantalla: dibujos, narrador y fotos de archivo."""
        if self._med is None:
            trab = self.dibujar()
            m = dibujos.elegir(trab, self.g["dibujos"], self.dib, self._elegidos())
            med = {k: {**v, "src": (self.dib / f"{k}.png").as_uri()} for k, v in m.items()}
            narr = self.estilo_dir / "narrador"
            for k, v in json.loads((narr / "medidas.json").read_text(encoding="utf-8")).items():
                med[f"narrador/{k}"] = {**v, "src": (narr / f"{k}.png").as_uri()}
            self._med = med
        return self._med

    def _foto(self, p: dict):
        clave = hashlib.sha1(json.dumps([p["archivo"], p.get("recorte")]).encode()).hexdigest()[:12]
        dst = self.w / "fotos" / f"{clave}.jpg"
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            org = archivo.en_cache(p["archivo"], self.cache)
            if not self.cfg.fotos_archivo and archivo.sin_bajar(p, self.cache):   # las que ya se bajaron antes de apagarlas sí valen
                raise archivo.FotosApagadas([p["archivo"]])
            archivo.descargar(p["archivo"], org)
            im = archivo.leer_imagen(org)
            h, w = im.shape[:2]
            if p.get("recorte"):
                x0, y0, x1, y1 = p["recorte"]
                im = im[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
            e = min(1, 2200 / max(im.shape[:2]))
            if e < 1:
                im = cv2.resize(im, None, fx=e, fy=e, interpolation=cv2.INTER_AREA)
            archivo.guardar_imagen(dst, im)
        im = archivo.leer_imagen(dst)
        return f"foto/{clave}", {"w": im.shape[1], "h": im.shape[0], "src": dst.as_uri()}

    # ------------------------------------------------------------ voz
    def _bloques(self):
        return ([(self.g, self.w, "largo")] if self.g["escenas"] else []) + [(s, self.w / f"short{i + 1}", "short") for i, s in enumerate(self.g.get("shorts", []))]

    def voz(self) -> None:
        por_modelo = {}
        for b, w, _ in self._bloques():
            v = self._voz_de(w)
            por_modelo.setdefault(v.modelo, (v, []))[1].append((b["escenas"], w / "voz"))
        for v, trabajos in por_modelo.values():
            voz.presintetizar_parrafos(trabajos, v, self.cfg, self.tema.get("idioma", "es"))
        for b, w, r in self._bloques():
            tl = self._tl(b, w, r)
            print(f"  voz {w.name if r == 'short' else 'largo'}: {tl[-1]['e']:.1f} s, {len(tl)} planos de {tl[-1]['e'] / len(tl):.1f} s, "
                  f"{sum(len(e['t'].split()) for e in b['escenas']) / tl[-1]['e'] * 60:.0f} palabras/min", flush=True)

    # ------------------------------------------------------------ montaje
    def montaje(self, b: dict, w: Path, ritmo: str) -> tuple[Path, dict]:
        vert = ritmo == "short"
        W, H = (1080, 1920) if vert else (1920, 1080)
        tl = self._tl(b, w, ritmo)
        total = round((tl[-1]["e"] + (0.6 if vert else 1.0)) * FPS) / FPS
        med, planos, usadas = self.medidas(), [], {}
        for k, (p, t) in enumerate(zip(b["escenas"], tl)):
            q = {**p, "s": t["s"], "e": t["e"] if k + 1 < len(tl) else total, "palabras": t["palabras"]}
            usa = []
            for n in p["_dibujos"]:
                nn = n + "__v" if vert and n + "__v" in med else n
                if nn not in med:
                    raise RuntimeError(f"falta el dibujo «{nn}» (narrador: {sorted(x for x in med if x.startswith('narrador/'))})")
                usa.append(nn)
                usadas[nn] = med[nn]
            if p["plano"] == "archivo":
                q["_foto"], m = self._foto(p)
                usadas[q["_foto"]] = m
                usa.append(q["_foto"])
            if p["plano"] == "mapa":
                q["_mapa"] = mapa.trazos(p, W, H)
            q["_usa"] = usa
            planos.append(q)
        m = {"W": W, "H": H, "tema": self.tema, "medidas": usadas, "planos": planos, "total": total}
        if vert and b.get("gancho"):
            m["gancho"] = b["gancho"].upper()
            m["gancho_dura"] = round(max(1.8, min(2.8, planos[1]["e"])), 2)
            for q in planos:
                if q["s"] < m["gancho_dura"]:
                    q["_gancho"] = True  # mientras está la franja no sale el título del plano
        f = w / "montaje.json"
        w.mkdir(parents=True, exist_ok=True)
        txt = json.dumps(m, ensure_ascii=False)
        if not f.exists() or f.read_text(encoding="utf-8") != txt:
            f.write_text(txt, encoding="utf-8")
        return f, m

    def _render(self, *a) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, "-m", "motor.montaje.render", *map(str, a)], cwd=str(RAIZ))

    @staticmethod
    def _esperar(ps: list[subprocess.Popen]) -> None:
        for p in ps:
            if p.wait():
                for o in ps:
                    if o.poll() is None:
                        o.kill()
                raise RuntimeError(f"el montaje terminó con código {p.returncode}")

    def revisar(self, solo=None) -> list[Path]:
        """Dos capturas de cada plano en hojas, para verlo TODO antes de montar."""
        sal = []
        for b, w, r in self._bloques():
            f, m = self.montaje(b, w, r)
            cap = w / "capturas"
            shutil.rmtree(cap, ignore_errors=True)
            self._esperar([self._render("hoja", f, cap, *([solo] if solo else []))])
            fs = sorted(cap.glob("*.jpg"))
            a, al, col, por = (270, 480, 8, 24) if r == "short" else (480, 270, 4, 24)
            for k in range(0, len(fs), por):
                c = []
                for x in fs[k:k + por]:
                    im = cv2.resize(archivo.leer_imagen(x), (a, al), interpolation=cv2.INTER_AREA)
                    cv2.putText(im, x.stem[1:4], (5, al - 8), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 1, cv2.LINE_AA)
                    c.append(im)
                while len(c) % col:
                    c.append(np.zeros((al, a, 3), np.uint8))
                dst = w / f"revision_{k // por + 1}.jpg"
                archivo.guardar_imagen(dst, np.vstack([np.hstack(c[j:j + col]) for j in range(0, len(c), col)]), 86)
                sal.append(dst)
        return sal

    def render(self, b: dict, w: Path, ritmo: str, salida: Path) -> Path:
        f, m = self.montaje(b, w, ritmo)
        ev = w / "eventos.json"
        self._esperar([self._render("datos", f, ev)])
        datos = json.loads(ev.read_text(encoding="utf-8"))
        sonido.mezclar(w / "voz" / "voz.wav", [e for p in datos for e in p["ev"]], m["total"], w / "mezcla.wav",
                       ritmo == "short", self.tema.get("volumen_musica", 0.10), ffmpeg=self.cfg.ffmpeg)
        cortes = cortes_trozos(round(m["total"] * FPS), self.cfg.procesos_montaje)
        trozos = [w / f"trozo{k}.mp4" for k in range(len(cortes) - 1)]
        self._esperar([self._render("video", f, t, a, z, self.cfg.ffmpeg) for t, a, z in zip(trozos, cortes, cortes[1:])])
        (w / "trozos.txt").write_text("\n".join(f"file '{t.name}'" for t in trozos), encoding="utf-8")
        tmp = w / "final.mp4"
        subprocess.run([self.cfg.ffmpeg, "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", "trozos.txt", "-i", "mezcla.wav",
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{m['total']:.3f}",
                        "-movflags", "+faststart", tmp.name], cwd=w, check=True)
        tmp.replace(salida)
        for t in trozos:
            t.unlink()
        return Path(salida)

    def _si_cambio(self, b: dict, w: Path, ritmo: str, dst: Path) -> Path:
        """Monta solo si cambió algo (guion, voz, dibujos). Si lo que cambió es una plantilla, borra el .mp4 para rehacerlo."""
        f, _ = self.montaje(b, w, ritmo)
        huella, marca = hashlib.sha1(f.read_bytes()).hexdigest(), w / "hecho.sha1"
        if dst.exists() and marca.exists() and marca.read_text() == huella:
            os.utime(dst)   # está al día con el guion de ahora: la aplicación lo sabe por la fecha
            print(f"  {dst.name}: ya estaba hecho")
            return dst
        self.render(b, w, ritmo, dst)
        marca.write_text(huella)
        print(f"  listo {dst.name}", flush=True)
        return dst

    def largo(self, salida: Path) -> Path:
        return self._si_cambio(self.g, self.w, "largo", Path(salida))

    def shorts(self) -> None:
        for i, s in enumerate(self.g.get("shorts", []), 1):
            self._si_cambio(s, self.w / f"short{i}", "short", self.carpeta / f"short{i}.mp4")


def _duracion(cfg: Config, ruta: Path) -> float:
    out = subprocess.run([cfg.ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(ruta)],
                         capture_output=True, text=True).stdout
    return float(out.strip())


def ejecutar(estilo_dir: Path, g: dict, carpeta: Path, paso: str, cfg: Config, argumentos: tuple[str, ...] = (),
             solo: tuple[str, ...] = ()) -> None:
    if paso not in PASOS:
        raise ValueError(f"paso «{paso}» desconocido; hay {', '.join(PASOS)}")
    for exe, pasos in ((cfg.ffmpeg, ("voz", "revisar", "largo", "shorts", "paquetes", "preparar", "todo")),
                       (cfg.ffprobe, ("largo", "todo"))):
        if paso in pasos and not shutil.which(exe):
            raise FaltaComponente(f"Falta {Path(exe).stem} («{exe}» no está instalado o no está en el PATH). "
                                  "Instálalo desde Componentes.")
    m = Motor(estilo_dir, g, carpeta, cfg)
    carpeta = m.carpeta
    solo_short = not g["escenas"]   # sin largo ni miniatura
    if paso in ("dibujos", "preparar", "todo"):
        todos = [(guion.nombre_plano(b, k), e) for b, x in enumerate([g, *g.get("shorts", [])]) for k, e in enumerate(x["escenas"], 1)]
        archivo.comprobar([e for _, e in todos], m.cache, cfg.fotos_archivo, [n for n, _ in todos])
        try:
            otros = {"solo": solo} if paso == "dibujos" and solo else {}
            semillas = tuple(int(a) for a in argumentos) or perfiles.semillas(cfg.dibujos_calidad)
            trab = m.dibujar(semillas if paso == "dibujos" else None, **otros)
        finally:
            klein.cerrar(cfg)
        if paso == "dibujos":
            print("hojas para revisar:", *dibujos.hojas(trab, m.dib), sep="\n  ")
            return
    if paso in ("miniatura", "preparar", "todo") and not solo_short:
        try:
            print("miniatura:", *miniatura.miniatura(g["miniatura"], carpeta, m.estilo_dir, m.tema, cfg), sep="\n  ", flush=True)
        finally:
            klein.cerrar(cfg)
    if paso in ("voz", "preparar", "todo"):
        klein.liberar(cfg)
        m.voz()
    if paso == "revisar":
        print("hojas para revisar:", *m.revisar(*argumentos[:1]), sep="\n  ")
    lv = carpeta / (paquetes.limpio(g["titulo"]) + ".mp4")
    if paso in ("largo", "todo") and not solo_short:
        m.largo(lv)
        print("largo:", lv, f"{_duracion(cfg, lv) / 60:.1f} min", flush=True)
    if paso in ("shorts", "todo"):
        m.shorts()
    if paso in ("paquetes", "todo"):
        if not solo_short and not lv.exists():
            raise RuntimeError(f"falta el largo: {lv}")
        hechos = paquetes.paquetes(g, carpeta, None if solo_short else lv, [] if solo_short else m._tl(g, m.w, "largo"), m.cache)
        print("paquetes listos:", *hechos, sep="\n  ")
