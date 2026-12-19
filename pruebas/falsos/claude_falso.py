"""Claude Code de mentira para las pruebas: imita su línea de órdenes y el formato stream-json.

Órdenes: `--version`, `--help`, `auth status`, `auth login` y `-p` (el pedido llega por la entrada estándar; su primera línea es
«Encargo: <nombre>»). Cada `-p` se anota en $CLAUDE_FALSO_LOG como {"args", "cwd", "encargo"}; las sesiones creadas
van en $CLAUDE_FALSO_LOG.sesiones.

Config opcional en el JSON de $CLAUDE_FALSO:
  pide_codigo («auth login» pregunta el código; vale «bien»), sesion_lenta (s que tarda en entrar),
  limite (texto del aviso de cuota), limite_encargo (solo ese encargo), pausa (s), sin_sesion, sin_restricted,
  guion (yaml que escribe «guion»), corregido (yaml que escribe «corregir»), rehacer / rehacer_siempre (nombres),
  revisar ({bloque, n, t} que cambia la primera revisión), tocar_fijo, mal_json (encargos que responden sin JSON),
  revisar_dibujo ({nombre, p}: la primera revisión cambia solo el prompt de ese dibujo),
  rehacer_cambia_prompt (al pedir rehacer, también arregla el prompt del primero que pide),
  toca_largo («sacar_shorts» también cambia el largo, el primer short y un dibujo), sacar_malo (escribe un short que no se
  puede armar), sacar_nada (no escribe ninguno),
  pausa_despues ({encargo: s}: hace su trabajo y luego tarda en responder), cambio_miniatura (texto nuevo de la miniatura).
"""
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ))
GUION = RAIZ / "pruebas" / "datos" / "guion_auto" / "guion.yaml"
GUION_SHORT = RAIZ / "pruebas" / "datos" / "guion_short" / "guion.yaml"


def _cfg() -> dict:
    f = os.environ.get("CLAUDE_FALSO")
    return json.loads(Path(f).read_text("utf-8")) if f and Path(f).exists() else {}


def _log() -> Path | None:
    f = os.environ.get("CLAUDE_FALSO_LOG")
    return Path(f) if f else None


def _primera(encargo: str) -> bool:
    """¿Es la primera vez que se pide este encargo? (la llamada en curso ya está anotada)."""
    return _veces(encargo) <= 1


def _veces(encargo: str) -> int:
    log = _log()
    if not log or not log.exists():
        return 0
    return sum(json.loads(l)["encargo"] == encargo for l in log.read_text("utf-8").splitlines() if l.strip())


def _sesion(args: list[str]) -> tuple[str | None, str | None]:
    """(sesión, error): sin --resume crea una nueva; con --resume la busca."""
    log = _log()
    f = Path(str(log) + ".sesiones") if log else None
    conocidas = f.read_text("utf-8").split() if f and f.exists() else []
    if "--resume" in args:
        s = args[args.index("--resume") + 1]
        return (s, None) if s in conocidas else (None, f"No conversation found with session ID: {s}")
    s = f"ses-{len(conocidas) + 1}"
    if f:
        f.write_text(" ".join([*conocidas, s]), "utf-8")
    return s, None


def _emitir(ev: dict) -> None:
    print(json.dumps(ev, ensure_ascii=False), flush=True)


def _cambiar(c: Path, bloque: str, n: int, t: str) -> None:
    from app.guiones import cambiar_texto
    cambiar_texto(c, bloque, n, t)


def _poner_prompt(c: Path, nombre: str, p: str) -> None:
    import io
    from ruamel.yaml import YAML
    y = YAML()
    y.preserve_quotes, y.width = True, 4096
    f = c / "guion.yaml"
    d = y.load(f.read_text("utf-8"))
    d["dibujos"][nombre.removesuffix("__v")]["p"] = p
    s = io.StringIO()
    y.dump(d, s)
    f.write_text(s.getvalue(), "utf-8")


def _poner_miniatura(c: Path, texto: list) -> None:
    import io
    from ruamel.yaml import YAML
    y = YAML()
    y.preserve_quotes, y.width = True, 4096
    f = c / "guion.yaml"
    d = y.load(f.read_text("utf-8"))
    d["miniatura"]["texto"] = texto
    s = io.StringIO()
    y.dump(d, s)
    f.write_text(s.getvalue(), "utf-8")


def _sacar_shorts(c: Path, cuantos: int, cfg: dict) -> None:
    """Agrega shorts como el de guion_auto, con un dibujo nuevo («pasto»)."""
    import io
    from ruamel.yaml import YAML
    y = YAML()
    y.preserve_quotes, y.width = True, 4096
    f, muestra = c / "guion.yaml", y.load(GUION.read_text("utf-8"))
    d = y.load(f.read_text("utf-8"))
    for n, p in muestra["dibujos"].items():
        d["dibujos"].setdefault(n, p)
    d["dibujos"]["pasto"] = {"p": "a wide field of tall green grass, empty scene without people"}
    for k in range(1, cuantos + 1):
        s = y.load(GUION.read_text("utf-8"))["shorts"][0]
        s["titulo"], s["refiere_largo"] = f"Nadie vio la CASA del mapa {'i' * k}", True
        s["descripcion"] = "¿Tú habrías ido a buscarla? La historia completa: {LARGO}"
        s["planos"][4] = {"t": "Pero allí solo había pasto.", "im": "pasto", "titulo": "SOLO PASTO"}
        if cfg.get("sacar_malo"):
            s["planos"][4]["t"] = "Pero allí había 3 casas."
        d.setdefault("shorts", []).append(s)
    if cfg.get("toca_largo"):
        d["largo"][2]["t"] = "Claude también cambió el largo."
        d["shorts"][0]["planos"][3]["t"] = "Y este short."
        d["dibujos"]["casa"]["p"] = "a different house"
    s = io.StringIO()
    y.dump(d, s)
    f.write_text(s.getvalue(), "utf-8")


def _tocar_fijos(c: Path) -> list[str]:
    f = c / "trabajo" / "claude" / "fijos.json"
    planos = json.loads(f.read_text("utf-8")).get("planos", []) if f.exists() else []
    for p in planos:
        _cambiar(c, p["bloque"], p["n"], "Claude cambió este texto.")
    return [f"{p['bloque']}:{p['n']}" for p in planos]


def _trabajar(encargo: str, pedido: str, cfg: dict, c: Path) -> tuple[dict | None, str]:
    """(datos, texto) de cada encargo; datos None = responde solo con texto."""
    if encargo == "tema":
        return {"tema": "La casa que apareció en el mapa", "pregunta": "¿Quién la puso ahí?",
                "por_que": "Nadie sabe quién la dibujó."}, "Elegí el tema."
    if encargo == "guion":
        shutil.copy(cfg.get("guion") or (GUION_SHORT if "Formato: solo un short" in pedido else GUION), c / "guion.yaml")
        return None, "Escribí el guion."
    if encargo == "sacar_shorts":
        if not cfg.get("sacar_nada"):
            _sacar_shorts(c, int(re.search(r"^Saca (\d+) short", pedido, re.M)[1]), cfg)
        return {"resumen": "Escogí el momento en que el inspector solo encuentra pasto."}, "Saqué los shorts."
    if encargo == "corregir":
        if cfg.get("corregido"):
            shutil.copy(cfg["corregido"], c / "guion.yaml")
        if cfg.get("tocar_fijo"):
            _tocar_fijos(c)
        return None, "Corregí los avisos."
    if encargo == "elegir_dibujos":
        cand = json.loads((c / "trabajo" / "claude" / "candidatos.json").read_text("utf-8"))
        rehacer = list(cfg.get("rehacer_siempre") or [])
        if _primera("elegir_dibujos"):
            rehacer += [n for n in cfg.get("rehacer") or [] if n not in rehacer]
        rehacer = [n for n in rehacer if n in cand]
        if rehacer and cfg.get("rehacer_cambia_prompt") and _primera("elegir_dibujos"):
            _poner_prompt(c, rehacer[0], "a different drawing, simple and clear, empty scene without people")
        elegidos = {n: s[-1] for n, s in cand.items() if s and n not in rehacer}
        return {"elegidos": elegidos, "rehacer": rehacer,
                "motivos": {n: f"Me quedo con la {s}." for n, s in elegidos.items()}}, "Elegí los dibujos."
    if encargo == "miniatura":
        return {"elegida": "miniatura_v2.png", "por_que": "Se lee mejor pequeña."}, "Elegí la miniatura."
    if encargo == "revisar":
        cambiados = []
        r = cfg.get("revisar")
        if r and _primera("revisar"):
            _cambiar(c, r["bloque"], r["n"], r["t"])
            cambiados.append(f"{r['bloque']}:{r['n']}")
        if cfg.get("tocar_fijo"):
            cambiados += [x for x in _tocar_fijos(c) if x not in cambiados]
        if (rd := cfg.get("revisar_dibujo")) and _primera("revisar"):
            _poner_prompt(c, rd["nombre"], rd["p"])
            return {"planos_cambiados": [], "resumen": f"Mejoré el dibujo {rd['nombre']}."}, "Revisé."
        return {"planos_cambiados": cambiados, "resumen": "Cambié lo que no se entendía." if cambiados else ""}, "Revisé."
    if encargo == "cambio" and cfg.get("cambio_miniatura"):
        _poner_miniatura(c, cfg["cambio_miniatura"])
        return {"planos_cambiados": [], "resumen": "Cambié el texto de la miniatura."}, "Hice el cambio."
    if encargo == "cambio":
        texto = re.search(r"^Pedido: (.*)$", pedido, re.M)
        plano = re.search(r"^Plano: (\S+) (\d+)$", pedido, re.M)
        bloque, n = (plano[1], int(plano[2])) if plano else ("largo", 1)
        _cambiar(c, bloque, n, texto[1] if texto else "Cambio.")
        return {"planos_cambiados": [f"{bloque}:{n}"], "resumen": f"Cambié el plano {n}."}, "Hice el cambio."
    return None, f"No conozco el encargo «{encargo}»."


def correr(args: list[str]) -> int:
    cfg = _cfg()
    pedido = sys.stdin.buffer.read().decode("utf-8")
    primera = pedido.splitlines()[0] if pedido.strip() else ""
    encargo = primera.removeprefix("Encargo:").strip() if primera.startswith("Encargo:") else "?"
    c = Path.cwd()
    log = _log()
    if log:
        with log.open("a", encoding="utf-8") as f:
            caja = sorted(n for n in ("CLAUDE.md", "CLAUDE.local.md", ".claude") if (c / n).exists())   # lo que leería al empezar
            f.write(json.dumps({"args": args, "cwd": str(c), "encargo": encargo, "caja": caja}, ensure_ascii=False) + "\n")
    sesion, error = _sesion(args)
    if error:
        print(error, file=sys.stderr, flush=True)
        return 1
    _emitir({"type": "system", "subtype": "init", "session_id": sesion, "cwd": str(c), "model": "falso"})
    if cfg.get("pausa"):
        time.sleep(float(cfg["pausa"]))
    _emitir({"type": "assistant", "session_id": sesion, "message": {"content": [
        {"type": "tool_use", "name": "Read", "input": {"file_path": str(c / "guion.yaml")}}]}})
    if cfg.get("limite") and cfg.get("limite_encargo") in (None, encargo):
        _emitir({"type": "result", "subtype": "success", "is_error": True, "result": cfg["limite"], "session_id": sesion})
        return 1
    datos, texto = _trabajar(encargo, pedido, cfg, c)
    if (cfg.get("pausa_despues") or {}).get(encargo):
        time.sleep(float(cfg["pausa_despues"][encargo]))
    ev = {"type": "result", "subtype": "success", "is_error": False, "result": texto, "session_id": sesion}
    if datos is not None and encargo not in (cfg.get("mal_json") or []):
        if "--json-schema" in args:
            ev["structured_output"] = datos
        else:
            ev["result"] = json.dumps(datos, ensure_ascii=False)
    _emitir(ev)
    return 0


def _marca() -> Path:
    """Existe cuando alguien entró con «auth login» (cada configuración de prueba empieza sin ella)."""
    return Path(os.environ["CLAUDE_FALSO"] + ".sesion")


def entrar(cfg: dict) -> int:
    print("Opening browser to sign in… If it didn't open, visit: https://claude.ai/oauth/authorize?code=falso", flush=True)
    time.sleep(cfg.get("sesion_lenta", 0.3))
    if cfg.get("pide_codigo"):
        print("Paste code here if prompted > ", end="", flush=True)
        if sys.stdin.readline().strip() != "bien":
            print("Invalid code", flush=True)
            return 1
    _marca().write_text("", "utf-8")
    print("Login successful.", flush=True)
    return 0


def main(args: list[str]) -> int:
    cfg = _cfg()
    if args[:1] == ["--version"]:
        print("9.9.9 (Claude Code)")
        return 0
    if args[:1] == ["--help"]:
        print("Usage: claude [options]\n  -p, --print\n  --tools <tools...>" + ("" if cfg.get("sin_restricted") else "\n  --restricted"))
        return 0
    if args[:2] == ["auth", "status"]:
        print(json.dumps({"loggedIn": not cfg.get("sin_sesion") or _marca().exists(), "authMethod": "claude.ai"}))
        return 0
    if args == ["auth", "login", "--claudeai"]:
        return entrar(cfg)
    if "-p" in args:
        return correr(args)
    print("orden desconocida", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
