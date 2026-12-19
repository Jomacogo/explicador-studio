"""La pausa por cuota de Claude: se puede detener, no pisa lo que decide la persona y no reintenta sin parar."""
import time

from app import claude, proyectos
from conftest import config_claude_falso, esperar


def _pausar(tmp_path, cfg, cola, monkeypatch, hasta):
    monkeypatch.setattr(type(cola), "MARGEN_REANUDAR", 0)
    monkeypatch.setattr(type(cola), "ESPERA_MINIMA", 0.3, raising=False)
    config_claude_falso(tmp_path, monkeypatch, limite=f"Claude AI usage limit reached|{int(hasta)}", limite_encargo="guion")
    pid = proyectos.nuevo(cfg, "", "fronteras", aleatorio=True, duracion="muestra", shorts=1, area="historia")
    t = esperar(cola.agregar(pid, "auto"), 60)
    assert t.estado == "pausado", t.mensaje
    t.pausado_en = time.time()
    return pid, t


def _suyos(cola, pid):
    return [x for x in cola._todos if x.proyecto == pid]


def test_detener_una_pausa_no_deja_que_siga_sola(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    pid, t = _pausar(tmp_path, cfg, cola, monkeypatch, time.time() + 1)
    config_claude_falso(tmp_path, monkeypatch)                       # la cuota ya volvió
    assert cola.cancelar(t.id)
    assert t.estado == "cancelado" and t.reanudar_en is None
    assert proyectos.leer(cfg, pid)["claude"].get("pausa_hasta") is None
    time.sleep(max(0, t.pausado_en + 6.5 - time.time()))   # pasada la hora (y los 5 s mínimos de antes)
    assert _suyos(cola, pid) == [t]


def test_seguir_tu_mismo_en_la_pausa_quita_el_temporizador(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    pid, t = _pausar(tmp_path, cfg, cola, monkeypatch, time.time() + 2)
    config_claude_falso(tmp_path, monkeypatch, pausa=30)
    t2 = cola.agregar(pid, "auto")                                    # «Seguir con Claude» antes de la hora
    limite = time.time() + 10
    while t2.estado != "corriendo":
        assert time.time() < limite
        time.sleep(0.05)
    assert cola.cancelar(t2.id)                                       # y luego «Detener»: quiere seguir a mano
    time.sleep(max(0, t.pausado_en + 7.5 - time.time()))
    assert _suyos(cola, pid) == [t, t2]


def test_si_no_puede_seguir_sola_lo_dice(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    pid, t = _pausar(tmp_path, cfg, cola, monkeypatch, time.time() + 1)
    config_claude_falso(tmp_path, monkeypatch, sin_sesion=True)       # cerró sesión en Claude mientras tanto
    claude._CACHE.clear()
    limite = time.time() + 10
    while "No pude seguir sola" not in (t.mensaje or ""):
        assert time.time() < limite, t.mensaje
        time.sleep(0.1)
    assert t.estado == "pausado" and t.reanudar_en is None


def test_hora_de_cuota_ya_pasada_espera_un_buen_rato(tmp_path, cfg_y_cola, monkeypatch):
    cfg, cola = cfg_y_cola
    pid, t = _pausar(tmp_path, cfg, cola, monkeypatch, time.time() - 120)   # Claude da una hora que ya pasó
    assert cola._temporizadores[pid].interval >= 15 * 60
    assert t.reanudar_en and t.reanudar_en >= time.time() + 14 * 60
