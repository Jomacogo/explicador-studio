"""Narración por párrafos con Qwen3-TTS (voz clonada) revisada por Whisper.

La síntesis corre en el entorno del motor de voz (motores/voz/sintetizar_qwen.py): este módulo arma el trabajo,
reutiliza los clips ya hechos, recorta las pausas largas y devuelve la línea de tiempo de cada plano.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

import soundfile

from motores import perfiles

from . import klein
from .config import Config

SINTETIZAR = Path(__file__).resolve().parent.parent / "motores" / "voz" / "sintetizar_qwen.py"


@dataclass
class Voz:
    nombre: str
    audio: Path
    texto: str
    modelo: str = "grande"   # grande | pequena (Config.voz_modelo)

    @property
    def huella(self) -> str:
        """Huella de la grabación de referencia y del modelo: si cambian con el mismo nombre, los clips viejos no valen.
        La del modelo grande es la de siempre, para no rehacer los videos anteriores."""
        h = hashlib.sha1(Path(self.audio).read_bytes()).hexdigest()[:12]
        return h if self.modelo == "grande" else f"{h}:{self.modelo}"


def resolver_voz(nombre: str, estilo_dir: Path, cfg: Config) -> Voz:
    """Primero las voces de la persona (datos/voces/<nombre>/ref.*), luego la del estilo (estilo/voz/<nombre>.*)."""
    for base, txt in ((cfg.datos / "voces" / nombre / "ref", cfg.datos / "voces" / nombre / "ref.txt"),
                      (Path(estilo_dir) / "voz" / nombre, Path(estilo_dir) / "voz" / f"{nombre}.txt")):
        for ext in (".wav", ".mp3"):
            audio = base.with_name(base.name + ext)
            if audio.exists() and txt.exists():
                return Voz(nombre, audio, txt.read_text(encoding="utf-8").strip(), cfg.voz_modelo)
    raise FileNotFoundError(f"No encuentro la voz «{nombre}»: ni en {cfg.datos / 'voces'} ni en el estilo {Path(estilo_dir).name}")


def _modo(voz: Voz, idioma: str) -> str:
    return f"qwen-parrafos:{voz.nombre}:{voz.huella}:{idioma}|"


def modelo_grabado(carpeta: Path, voz: Voz, idioma: str = "es") -> str | None:
    """Con qué modelo se grabó esa carpeta con esta misma voz; None si no está grabada o la voz es otra."""
    try:
        modo = (Path(carpeta) / "voz.modo").read_text(encoding="utf-8")
    except OSError:
        return None
    return next((m for m in perfiles.VOCES if modo.startswith(_modo(replace(voz, modelo=m), idioma))), None)


def duracion_wav(ruta: Path) -> float:
    return soundfile.info(str(ruta)).duration


def _vigente(it: dict, voz: Voz, ref: str) -> bool:
    j = Path(it["wav"] + ".json")
    if not (j.exists() and Path(it["wav"]).exists()):
        return False
    try:
        c = json.loads(j.read_text(encoding="utf-8"))
    except ValueError:  # archivo a medias de un corte anterior: se vuelve a hacer
        return False
    return c.get("ref") == ref and c.get("texto") == it["texto"] and c.get("voz") == voz.nombre


def sintetizar(items: list[dict], voz: Voz, carpeta: Path, cfg: Config, idioma: str = "es") -> list[dict]:
    """items: [{"texto","wav"}] -> [{"pal","nota",...}] en el mismo orden (reutiliza lo ya sintetizado)."""
    ref, cfg = voz.huella, replace(cfg, voz_modelo=voz.modelo)   # el de la voz, que puede no ser el elegido en Ajustes
    pend = [it for it in items if not _vigente(it, voz, ref)]
    if pend:
        if not Path(cfg.voz_python).exists():
            raise RuntimeError(f"Falta el motor de voz ({cfg.voz_python}). Instálalo desde Componentes "
                               "o con «python -m motores.voz.instalar».")
        klein.liberar(cfg)  # Qwen necesita ~4,5 GB de la tarjeta: se descargan los modelos de dibujo
        job = Path(carpeta) / "qwen_trabajo.json"
        job.parent.mkdir(parents=True, exist_ok=True)
        job.write_text(json.dumps({"voz": voz.nombre, "ref_audio": str(voz.audio), "ref_texto": voz.texto, "ref": ref,
                                   "idioma": idioma, "items": pend, "hf_home": str(cfg.hf_home), "whisper": perfiles.whisper(cfg),
                                   "lote": cfg.voz_lote, "repo": perfiles.repo_voz(cfg.voz_modelo),
                                   "vram_tope_gb": cfg.vram_tope_gb}, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "QWEN_LOTE": str(cfg.voz_lote),
               "HF_HOME": str(cfg.hf_home), "HF_HUB_DISABLE_TELEMETRY": "1"}
        if perfiles.voz_sin_internet(cfg):
            env["HF_HUB_OFFLINE"] = "1"
        r = subprocess.run([str(cfg.voz_python), "-u", str(SINTETIZAR), str(job)], env=env)
        if r.returncode:
            raise RuntimeError(f"El motor de voz terminó con código {r.returncode}")
    return [json.loads(Path(it["wav"] + ".json").read_text(encoding="utf-8")) for it in items]


# ---------------------------------------------------------------- narración por párrafos
# Frase a frase, la voz sonaba entrecortada (13 pausas largas por minuto). Párrafos enteros + pausas recortadas suena seguida.
RITMO = {"largo": {"frase": 0.36, "coma": 0.18, "parrafo": 0.48, "capitulo": 0.75, "tempo": 1.0},
         "short": {"frase": 0.24, "coma": 0.12, "parrafo": 0.26, "capitulo": 0.3, "tempo": 1.05}}
PALABRAS_PARRAFO = 42


def _parrafos(escenas):
    """[[índices de escena]]: corta en capítulo nuevo o, pasadas ~42 palabras, en el primer final de frase."""
    grupos, n = [], 0
    for i, es in enumerate(escenas):
        fin = i and re.search(r"[.?!…][»”\")]*$", escenas[i - 1]["t"].strip())
        if not grupos or es.get("cap") or es.get("parrafo") or (n >= PALABRAS_PARRAFO and fin):
            grupos.append([])
            n = 0
        grupos[-1].append(i)
        n += len(es["t"].split())
    return grupos


def _items_parrafos(escenas, carpeta):
    out = []
    for k, gr in enumerate(_parrafos(escenas)):
        texto = " ".join(" ".join(escenas[i]["t"].split()) for i in gr)
        out.append({"texto": re.sub(r"[«»“”\"]", "", texto), "wav": str(Path(carpeta) / f"p{k:03d}.wav")})
    return out


def presintetizar_parrafos(trabajos, voz: Voz, cfg: Config, idioma: str = "es") -> None:
    """trabajos: [(escenas, carpeta)] -> todas las voces del video con una sola carga del modelo."""
    items = []
    for escenas, carpeta in trabajos:
        Path(carpeta).mkdir(parents=True, exist_ok=True)
        items += _items_parrafos(escenas, carpeta)
    if items:
        sintetizar(items, voz, Path(trabajos[0][1]), cfg, idioma)


def voz_parrafos(escenas, carpeta, voz: Voz, cfg: Config, ritmo="largo", ajuste=None, idioma="es"):
    """ajuste: cambios del estilo sobre RITMO (p. ej. {"tempo": 0.92}); no obliga a grabar de nuevo. Devuelve la línea de tiempo [{i, t, s, e, palabras}] (una entrada por escena, sin huecos entre ellas) y deja voz.wav."""
    import wave
    import numpy as np
    carpeta, R = Path(carpeta), {**RITMO[ritmo], **(ajuste or {})}
    carpeta.mkdir(parents=True, exist_ok=True)
    modo = _modo(voz, idioma) + json.dumps(R)
    tl_path, modo_path = carpeta / "timeline.json", carpeta / "voz.modo"
    if tl_path.exists() and modo_path.exists() and modo_path.read_text(encoding="utf-8") == modo:
        viejo = json.loads(tl_path.read_text(encoding="utf-8"))
        if [v["t"] for v in viejo] == [e["t"] for e in escenas]:
            return viejo
    items = _items_parrafos(escenas, carpeta)
    clips = sintetizar(items, voz, carpeta, cfg, idioma)
    grupos, trozos, pals, t = _parrafos(escenas), [], {}, 0.0
    for k, (gr, it, clip) in enumerate(zip(grupos, items, clips)):
        with wave.open(it["wav"]) as w:
            sr = w.getframerate()
            y = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        pal = clip["pal"]
        destinos = [(i, w) for i in gr for w in escenas[i]["t"].split()]
        assert len(destinos) == len(pal), f"párrafo {k}: {len(destinos)} palabras en el guion y {len(pal)} en la voz"
        ini, n6 = max(pal[0]["s"] - 0.05, 0), int(sr * 0.006)
        cortes, salida = [], t
        for a, b in zip(pal, pal[1:] + [None]):
            i, w = destinos.pop(0)
            pals.setdefault(i, []).append({"w": w, "s": round(a["s"] - ini + salida, 3), "e": round(a["e"] - ini + salida, 3)})
            if b is None:
                cortes.append((ini, min(a["e"] + 0.18, len(y) / sr)))
                break
            tope = R["frase"] if re.search(r"[.?!:…]$", a["w"]) else R["coma"]
            if b["s"] - a["e"] > tope + 0.06:
                c1, c2 = a["e"] + tope / 2, b["s"] - tope / 2
                cortes.append((ini, c1))
                salida += c1 - ini
                ini = c2
        for c1, c2 in cortes:
            x = y[int(c1 * sr):int(c2 * sr)].copy()
            if len(x) > 2 * n6:
                x[:n6] *= np.linspace(0, 1, n6)
                x[-n6:] *= np.linspace(1, 0, n6)
            trozos.append(x)
            t += len(x) / sr
        sig = grupos[k + 1][0] if k + 1 < len(grupos) else None
        pausa = 0.0 if sig is None else R["capitulo"] if escenas[sig].get("cap") else R["parrafo"]
        trozos.append(np.zeros(int(pausa * sr), np.float32))
        t += int(pausa * sr) / sr
    y = np.concatenate(trozos)
    crudo = carpeta / "voz_natural.wav"
    with wave.open(str(crudo), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(sr)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    filtro = [f"atempo={R['tempo']}"] if R["tempo"] != 1.0 else []
    subprocess.run([cfg.ffmpeg, "-loglevel", "error", "-y", "-i", str(crudo), "-af", ",".join(filtro + ["aresample=48000"]),
                    "-ac", "1", str(carpeta / "voz.wav")], check=True)
    total = duracion_wav(carpeta / "voz.wav")
    for ps in pals.values():
        for p in ps:
            p["s"], p["e"] = round(p["s"] / R["tempo"], 3), round(p["e"] / R["tempo"], 3)
    ini = [0.0 if i == 0 else max(pals[i][0]["s"] - 0.07, 0) for i in range(len(escenas))]  # el corte cae justo antes de la palabra
    tl = [{"i": i, "t": es["t"], "s": ini[i], "e": ini[i + 1] if i + 1 < len(escenas) else total, "palabras": pals[i]}
          for i, es in enumerate(escenas)]
    tl_path.write_text(json.dumps(tl, ensure_ascii=False), encoding="utf-8")
    modo_path.write_text(modo, encoding="utf-8")
    return tl
