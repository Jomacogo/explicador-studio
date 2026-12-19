"""Sintetiza narración con Qwen3-TTS (voz clonada) y verifica cada clip con Whisper. Corre en el entorno del motor de voz.

  <motores/voz/.venv>/python sintetizar_qwen.py trabajo.json

trabajo.json = {"voz": nombre, "ref_audio": ruta, "ref_texto": "lo que dice la referencia", "ref": huella,
                "idioma": "es", "items": [{"texto": "...", "wav": ".../p000.wav"}],
                "hf_home": carpeta de modelos, "whisper": {"modelo", "dispositivo", "tipo"}, "lote": 3,
                "repo": modelo de Qwen3-TTS, "vram_tope_gb": tope de memoria de la tarjeta (o null)}

Por cada item escribe el wav (24 kHz) y <wav>.json = {"texto","voz","ref","pal":[{"w","s","e"}],"nota","intentos","ok"}.
"pal" usa las palabras del guion (con su puntuación) y los tiempos que oye Whisper: sirven para los subtítulos.
Si Whisper no reconoce bien el texto (palabras saltadas o inventadas) se repite con otra semilla.
"""
import difflib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path
from types import SimpleNamespace

from num2words import num2words

IDIOMAS = {"es": "Spanish", "en": "English", "pt": "Portuguese", "fr": "French", "de": "German", "it": "Italian"}
LOTE = int(os.environ.get("QWEN_LOTE", "3"))
REPO = "Qwen/Qwen3-TTS-12Hz-1.7B-Base"
UMBRAL = 0.86      # fracción mínima de palabras del guion que Whisper debe reconocer
SOBRA_MAX = 0.20   # fracción máxima de palabras de más (alucinación)
INTENTOS = 4
IDIOMA = "es"


def _importar():
    """Las librerías pesadas se cargan solo al sintetizar (así las funciones de texto se pueden probar sin ellas)."""
    global librosa, np, sf, torch, WhisperModel, Qwen3TTSModel
    import librosa
    import numpy as np
    import soundfile as sf
    import torch
    from faster_whisper import WhisperModel
    from qwen_tts import Qwen3TTSModel


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- texto
def _sin_tildes(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def palabras_norm(texto, idioma=None):
    """[(palabra_normalizada, índice_de_token)] — cifras expandidas a palabras para comparar con Whisper."""
    idioma = idioma or IDIOMA
    out = []
    for i, tok in enumerate(texto.split()):
        for parte in re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", tok.lower()):
            if parte[0].isdigit():
                try:
                    ps = num2words(int(re.sub(r"[.,]", "", parte)), lang=idioma).split()
                except Exception:
                    ps = [parte]
            else:
                ps = [parte]
            out += [(_sin_tildes(p), i) for p in ps]
    return out


def alinear(texto, oidas, dur):
    """oidas: palabras de Whisper. Devuelve (pal, nota, sobra)."""
    tokens = texto.split()
    S = palabras_norm(texto)
    W = [(p, w.start, w.end) for w in oidas for p, _ in palabras_norm(w.word)]
    sm = difflib.SequenceMatcher(None, [x[0] for x in S], [x[0] for x in W], autojunk=False)
    ini, fin = [None] * len(tokens), [None] * len(tokens)
    ok = 0
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            ti, (_, s, e) = S[a + k][1], W[b + k]
            ini[ti] = s if ini[ti] is None else min(ini[ti], s)
            fin[ti] = e if fin[ti] is None else max(fin[ti], e)
            ok += 1
    nota = ok / max(len(S), 1)
    sobra = (len(W) - ok) / max(len(S), 1)
    # varias palabras del guion en una sola de Whisper («mil ochocientos diecinueve» = «1819»): se reparte el tramo
    i = 0
    while i < len(tokens):
        j = i + 1
        while ini[i] is not None and j < len(tokens) and (ini[j], fin[j]) == (ini[i], fin[i]):
            j += 1
        if j - i > 1:
            a, b = ini[i], fin[i]
            largos = [max(len(t), 2) for t in tokens[i:j]]
            acc = a
            for k, L in zip(range(i, j), largos):
                ini[k], acc = acc, acc + (b - a) * L / sum(largos)
                fin[k] = acc
        i = j
    # huecos (palabras que Whisper oyó distinto): se reparten por longitud entre los vecinos conocidos
    i = 0
    while i < len(tokens):
        if ini[i] is not None:
            i += 1
            continue
        j = i
        while j < len(tokens) and ini[j] is None:
            j += 1
        a = fin[i - 1] if i > 0 else (W[0][1] if W else 0.0)
        b = ini[j] if j < len(tokens) else max(a, (W[-1][2] if W else dur))
        if b <= a:
            b = a + 0.25 * (j - i)
        largos = [max(len(t), 2) for t in tokens[i:j]]
        tot, acc = sum(largos), a
        for k, L in zip(range(i, j), largos):
            ini[k], acc = acc, acc + (b - a) * L / tot
            fin[k] = acc
        i = j
    pal, prev = [], 0.0
    for t, s, e in zip(tokens, ini, fin):
        s = max(s, prev)
        e = max(e, s + 0.05)
        pal.append({"w": t, "s": round(s, 3), "e": round(e, 3)})
        prev = s
    return pal, round(nota, 3), round(sobra, 3)


# ---------------------------------------------------------------- modelos
def limitar_memoria(tope_gb):
    """Como si la tarjeta tuviera `tope_gb`: sirve para probar los niveles bajos en una tarjeta grande."""
    if tope_gb:
        total = torch.cuda.get_device_properties(0).total_memory
        torch.cuda.set_per_process_memory_fraction(min(1.0, tope_gb * 2**30 / total))


def sin_preguntar():
    """Al cargar el tokenizador, transformers 4.57 le pregunta a huggingface.co si el modelo es de Mistral, y sin internet
    se cae aunque todo esté en el PC. Qwen no lo es: se contesta aquí mismo lo que contestaría (que no)."""
    import huggingface_hub
    huggingface_hub.model_info = lambda *a, **k: SimpleNamespace(tags=None)


def cargar(repo):
    sin_preguntar()
    log(f"cargando {repo.split('/')[-1]}…")
    return Qwen3TTSModel.from_pretrained(repo, device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa")


WHISPER = None


def oir(wav, sr):
    a = librosa.resample(np.asarray(wav, dtype=np.float32), orig_sr=sr, target_sr=16000)
    segs, _ = WHISPER.transcribe(a, language=IDIOMA, word_timestamps=True, beam_size=5,
                                 condition_on_previous_text=False, vad_filter=False)
    return [w for s in segs for w in s.words]


def evaluar(texto, wav, sr):
    dur = len(wav) / sr
    oidas = oir(wav, sr)
    oido = " ".join(w.word.strip() for w in oidas)
    pal, nota, sobra = alinear(texto, oidas, dur)
    n = len(texto.split())
    bien = dur <= n * 0.85 + 3 and ((nota >= UMBRAL and sobra <= SOBRA_MAX) or _casi_igual(texto, oido))
    return bien, pal, nota, sobra, dur


def _casi_igual(texto, oido):
    """Frases cortas (los ganchos): una sola palabra oída distinto ya baja de 0,86. Se comparan las letras seguidas,
    así «a cavar» / «acabar» o un nombre francés escrito de otra forma no cuentan como fallo."""
    a, b = ("".join(p for p, _ in palabras_norm(x)) for x in (texto, oido))
    return len(texto.split()) <= 9 and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= 0.88


def cortar_cola(w, sr, pal, margen=0.35):
    """Quita lo que haya después de la última palabra (soplidos, chasquidos) con un fundido corto."""
    fin = int((pal[-1]["e"] + margen) * sr) if pal else len(w)
    if fin >= len(w):
        return w
    w, n = np.array(w[:fin], dtype=np.float32), int(0.04 * sr)
    w[-n:] *= np.linspace(1, 0, n, dtype=np.float32)
    return w


def guardar(it, trabajo, w, sr, pal, nota, n, ok):
    """Cada clip se escribe en cuanto está listo: si el proceso se corta, lo hecho no se pierde."""
    sf.write(it["wav"], cortar_cola(w, sr, pal), sr)
    j = Path(it["wav"] + ".json")
    tmp = j.with_name(j.name + ".tmp")
    tmp.write_text(json.dumps({"texto": it["texto"], "voz": trabajo["voz"], "ref": trabajo.get("ref"), "pal": pal,
                               "nota": nota, "intentos": n, "ok": ok}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(j)


def generar(m, textos, voces, semilla):
    """Un lote; si no cabe en la memoria de la tarjeta, se parte en dos y se reintenta."""
    maxpal = max(len(x.split()) for x in textos)
    torch.manual_seed(semilla)
    try:
        return m.generate_voice_clone(text=textos, language=[IDIOMAS.get(IDIOMA, "Auto")] * len(textos),
                                      voice_clone_prompt=voces, max_new_tokens=int(12.5 * (maxpal * 0.9 + 4)))
    except torch.cuda.OutOfMemoryError:
        if len(textos) == 1:
            raise
    torch.cuda.empty_cache()
    k = len(textos) // 2
    log(f"  sin memoria con {len(textos)} clips: se parte el lote")
    w1, sr = generar(m, textos[:k], voces[:k], semilla)
    w2, _ = generar(m, textos[k:], voces[k:], semilla + 1)
    return list(w1) + list(w2), sr


def main():
    global WHISPER, IDIOMA, LOTE
    trabajo = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    if trabajo.get("hf_home"):
        os.environ["HF_HOME"] = trabajo["hf_home"]
    IDIOMA, LOTE = trabajo.get("idioma", "es"), int(trabajo.get("lote", LOTE))
    _importar()
    items = trabajo["items"]
    t0 = time.time()
    w = trabajo.get("whisper") or {}
    WHISPER = WhisperModel(w.get("modelo", "small"), device=w.get("dispositivo", "cuda"), compute_type=w.get("tipo", "float16"),
                           download_root=str(Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"))
    limitar_memoria(trabajo.get("vram_tope_gb"))
    m = cargar(trabajo.get("repo") or REPO)
    y, sr0 = librosa.load(trabajo["ref_audio"], sr=None, mono=True)
    prompt = m.create_voice_clone_prompt(ref_audio=(y, sr0), ref_text=trabajo["ref_texto"])[0]
    log(f"modelos listos en {time.time() - t0:.0f}s; {len(items)} clips")

    pendientes = sorted(range(len(items)), key=lambda k: len(items[k]["texto"]))
    mejor, hechos, audio_total = {}, 0, 0.0
    for intento in range(INTENTOS):
        if not pendientes:
            break
        fallan = []
        for b in range(0, len(pendientes), LOTE):
            grupo = pendientes[b:b + LOTE]
            textos = [items[k]["texto"] for k in grupo]
            t1 = time.time()
            wavs, sr = generar(m, textos, [prompt] * len(grupo), 1234 + 97 * intento + b)
            for k, w in zip(grupo, wavs):
                bien, pal, nota, sobra, dur = evaluar(items[k]["texto"], w, sr)
                punt = (bien, nota - sobra)  # una toma que pasó nunca pierde contra una que no
                if k not in mejor or punt > mejor[k][0]:
                    mejor[k] = (punt, w, sr, pal, nota, intento + 1)
                if bien:
                    guardar(items[k], trabajo, w, sr, pal, nota, intento + 1, True)
                    mejor[k] = (punt,)  # ya está en disco: no ocupar memoria
                    hechos += 1
                    audio_total += dur
                else:
                    fallan.append(k)
                    log(f"  repetir clip {k}: nota {nota} sobra {sobra} {dur:.1f}s")
            gen = sum(len(w) for w in wavs) / sr
            log(f"intento {intento + 1} lote {b // LOTE + 1}: {len(grupo)} clips, {gen:.0f}s de audio en "
                f"{time.time() - t1:.0f}s · {hechos}/{len(items)} listos")
        pendientes = fallan
    for k in pendientes:
        _, w, sr, pal, nota, n = mejor[k]
        guardar(items[k], trabajo, w, sr, pal, nota, n, False)
        log(f"AVISO: escuchar {items[k]['wav']} (nota {nota}): «{items[k]['texto']}»")
    if pendientes:
        log(f"AVISO: {len(pendientes)} clips quedaron con la mejor versión aunque no pasaron la verificación")
    log(f"FIN {len(items)} clips en {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
