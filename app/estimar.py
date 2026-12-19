"""Tiempos estimados del perfil Máxima (RTX 4060 Ti 8 GB), medidos el 16-dic-2026 (docs/pruebas/2026-12-plan-1.md).

Medido con Constantinopla (96 + 15 + 15 planos; 1097 + 121 + 129 palabras; 73 imágenes con las verticales):
dibujos 1426 s (una semilla por dibujo), miniaturas 227 s, voz 1216 s, largo 812 s, shorts 174 s,
paquetes 4 s, capturas de revisión 50 s.

El arranque de cada paso se midió con el guion mini en la prueba del aplicativo (16-dic, docs/pruebas/2026-12-plan-2.md):
voz 142 s, capturas 27 s y montaje 54-65 s para 5 planos y 28 palabras. Se descuenta de lo medido con Constantinopla,
así que los videos largos quedan igual.
"""
from __future__ import annotations

COMFY_S = 90                                  # arrancar ComfyUI y cargar FLUX.2 klein
IMAGEN_S = (1426 - COMFY_S) / 73
MINIATURA_S = 227
VOZ_CARGA_S = 110                             # cargar Qwen3-TTS y Whisper y calentar
VOZ_POR_PALABRA = (1216 - VOZ_CARGA_S) / (1097 + 121 + 129)
MONTAJE_ARRANQUE_S = 35                       # abrir el navegador del montaje y preparar ffmpeg
LARGO_POR_PALABRA = (812 - MONTAJE_ARRANQUE_S) / 1097
SHORT_POR_PALABRA = 174 / (121 + 129)
PAQUETES_S = 4
REVISAR_ARRANQUE_S = 25                       # abrir el navegador de las capturas
REVISAR_POR_PLANO = (50 - REVISAR_ARRANQUE_S) / (96 + 15 + 15)

# Niveles más livianos: cuánto más tarda cada imagen y cada palabra frente a «completa» y «grande». Medido el 18-dic-2026 con
# la misma muestra de 260 palabras y 17 imágenes por semilla, limitando la memoria de la RTX 4060 Ti a 6 y 4 GB:
# dibujos y miniaturas 1128 s (media) y 792 s (liviana, una semilla); voz pequeña 570 s.
FACTOR_DIBUJO = {"completa": 1.0, "media": 1.3, "liviana": 1.5}
FACTOR_VOZ = {"grande": 1.0, "pequena": 1.75}


def _candidatos(nivel: str) -> int:
    from motores import perfiles
    return len(perfiles.semillas(nivel))


def _bloques(g: dict) -> list[list[dict]]:
    return [g.get("escenas", [])] + [s.get("escenas", []) for s in g.get("shorts", [])]


def _palabras(escenas: list[dict]) -> int:
    return sum(len(str(e.get("t", "")).split()) for e in escenas)


def imagenes(g: dict) -> int:
    """Imágenes por semilla, contando las versiones verticales (como guion.resumen)."""
    formas = g.get("formas", {})
    return sum(len(v) for v in formas.values()) + sum(1 for n in g.get("dibujos", {}) if n not in formas)


def fases(tipo: str, g: dict, opciones: dict | None = None, nivel: str = "completa", voz: str = "grande") -> list[tuple[str, int]]:
    """[(fase, segundos)] en el orden en que el motor las recorre, con la calidad de dibujos y la voz elegidas."""
    opciones = opciones or {}
    b = _bloques(g)
    imagen = IMAGEN_S * FACTOR_DIBUJO[nivel]
    voz_s = (VOZ_CARGA_S + sum(_palabras(x) for x in b) * VOZ_POR_PALABRA) * FACTOR_VOZ[voz]
    montaje = MONTAJE_ARRANQUE_S + _palabras(b[0]) * LARGO_POR_PALABRA + sum(_palabras(x) for x in b[1:]) * SHORT_POR_PALABRA + PAQUETES_S
    dibujos = lambda semillas: COMFY_S + semillas * imagenes(g) * imagen  # noqa: E731
    mini = [("miniatura", MINIATURA_S)] if b[0] or len(b) == 1 else []   # solo un short: sin miniatura
    tabla = {
        "dibujos": [("dibujos", dibujos(_candidatos(nivel))), *mini],
        "otros": [("dibujos", COMFY_S + 2 * max(1, len(opciones.get("nombres") or [])) * imagen)],
        "voz": [("voz", voz_s)],
        "revisar": [("revisar", REVISAR_ARRANQUE_S + sum(len(x) for x in b) * REVISAR_POR_PLANO)],
        "listo": [("montaje", montaje)],
        "todo": [("dibujos", dibujos(1)), *mini, ("voz", voz_s), ("montaje", montaje)],
    }
    if tipo not in tabla:
        raise ValueError(f"tipo de trabajo «{tipo}» desconocido")
    return [(f, round(s)) for f, s in tabla[tipo]]


def segundos(tipo: str, g: dict, opciones: dict | None = None, nivel: str = "completa", voz: str = "grande") -> int:
    return sum(s for _, s in fases(tipo, g, opciones, nivel, voz))


def restante(inicio: float, hecho: int, total: int, ahora: float) -> int | None:
    """Lo que falta al ritmo que se lleva; None si todavía no hay con qué calcularlo."""
    if hecho <= 0 or total <= 0:
        return None
    return max(0, round((ahora - inicio) / hecho * (total - hecho)))


# --- modo automático con Claude: medido en la prueba real del 17-dic (docs/pruebas/2026-12-plan-3.md) ----------
# Muestra de 273 palabras, 29 planos y 12 imágenes: tema 25 s, guion ~300 s (con una vuelta de corrección), elegir
# 30 s (Claude mira hojas con los candidatos juntos, no imagen por imagen), revisar 151 s (dos vueltas).
CLAUDE_TEMA_S = 40
CLAUDE_GUION_S = 180                          # + CLAUDE_GUION_POR_PALABRA por palabra
CLAUDE_GUION_POR_PALABRA = 0.45
CLAUDE_ELEGIR_S = 20                          # + CLAUDE_ELEGIR_POR_IMAGEN por imagen que mira
CLAUDE_ELEGIR_POR_IMAGEN = 0.5
CLAUDE_MINIATURA_S = 15
CLAUDE_REVISAR_S = 75                         # + CLAUDE_REVISAR_POR_PLANO por plano
CLAUDE_REVISAR_POR_PLANO = 1.5
FASES_AUTO = ("tema", "guion", "dibujos", "miniatura", "elegir", "voz", "revisar", "montaje")


def g_aproximado(palabras: int, shorts: int) -> dict:
    """Un guion de mentira con las proporciones de los de verdad, para estimar antes de que exista.
    Con 0 palabras no lleva largo: es el de un video que es solo un short."""
    def plano(n):
        return {"t": " ".join(["x"] * max(1, round(n)))}
    n_largo = max(1, round(palabras / 11.4)) if palabras else 0
    sh = [{"escenas": [plano(110 / 9) for _ in range(9)]} for _ in range(shorts)]
    total = palabras + 110 * shorts
    return {"escenas": [plano(palabras / n_largo) for _ in range(n_largo)], "shorts": sh,
            "dibujos": {f"d{k}": {} for k in range(max(1, round(total / 18.5)))}, "formas": {}}


def fases_auto(g: dict, pendientes: set[str], aleatorio: bool, nivel: str = "completa", voz: str = "grande") -> list[tuple[str, int]]:
    """[(fase, segundos)] del trabajo automático, solo las pendientes, en el orden en que se hacen."""
    b = _bloques(g)
    palabras = sum(_palabras(x) for x in b)
    planos = sum(len(x) for x in b)
    ims = imagenes(g)
    cand = _candidatos(nivel)
    voz_s = (VOZ_CARGA_S + palabras * VOZ_POR_PALABRA) * FACTOR_VOZ[voz]
    montaje = MONTAJE_ARRANQUE_S + _palabras(b[0]) * LARGO_POR_PALABRA + sum(_palabras(x) for x in b[1:]) * SHORT_POR_PALABRA + PAQUETES_S
    tabla = {
        "tema": CLAUDE_TEMA_S if aleatorio else 0,
        "guion": CLAUDE_GUION_S + palabras * CLAUDE_GUION_POR_PALABRA,
        "dibujos": COMFY_S + cand * ims * IMAGEN_S * FACTOR_DIBUJO[nivel],
        "miniatura": MINIATURA_S,
        "elegir": CLAUDE_ELEGIR_S + cand * ims * CLAUDE_ELEGIR_POR_IMAGEN + CLAUDE_MINIATURA_S,
        "voz": voz_s,
        "revisar": REVISAR_ARRANQUE_S + planos * REVISAR_POR_PLANO + CLAUDE_REVISAR_S + planos * CLAUDE_REVISAR_POR_PLANO,
        "montaje": montaje,
    }
    return [(f, round(tabla[f])) for f in FASES_AUTO if f in pendientes and tabla[f] > 0]


def fases_sacar_shorts(g: dict, cuantos: int, nivel: str = "completa", voz: str = "grande") -> list[tuple[str, int]]:
    """[(fase, segundos)] de sacar `cuantos` shorts (unas 110 palabras, 15 planos y 3 dibujos nuevos cada uno) del video `g`."""
    palabras, nuevos, ims, cand = 110 * cuantos, 15 * cuantos, 3 * cuantos, _candidatos(nivel)
    planos = sum(len(x) for x in _bloques(g)) + nuevos   # las capturas se hacen de todo el video
    tabla = [("guion", CLAUDE_GUION_S + palabras * CLAUDE_GUION_POR_PALABRA),
             ("dibujos", COMFY_S + cand * ims * IMAGEN_S * FACTOR_DIBUJO[nivel]),
             ("elegir", CLAUDE_ELEGIR_S + cand * ims * CLAUDE_ELEGIR_POR_IMAGEN),
             ("voz", (VOZ_CARGA_S + palabras * VOZ_POR_PALABRA) * FACTOR_VOZ[voz]),
             ("revisar", REVISAR_ARRANQUE_S + planos * REVISAR_POR_PLANO + CLAUDE_REVISAR_S + nuevos * CLAUDE_REVISAR_POR_PLANO),
             ("montaje", MONTAJE_ARRANQUE_S + palabras * SHORT_POR_PALABRA + PAQUETES_S)]
    return [(f, round(s)) for f, s in tabla]


def video_medio_s(nivel: str, voz: str) -> int:
    """Lo que tarda un video Medio (unas 1050 palabras) con 2 shorts, de punta a punta con Claude, en ese nivel."""
    g = g_aproximado(1050, 2)
    return sum(s for _, s in fases_auto(g, set(FASES_AUTO), False, nivel=nivel, voz=voz))
