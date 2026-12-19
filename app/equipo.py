"""Qué equipo tiene la persona y qué nivel le conviene, según la memoria de su tarjeta de video.

Se lee sin abrir ventanas ni cambiar nada: el registro de Windows (la memoria real de la tarjeta, que
`Win32_VideoController` corta en 4 GB) y, si hay NVIDIA, `nvidia-smi` con la consola oculta.
"""
from __future__ import annotations

import ctypes
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

SIN_VENTANA = 0x08000000  # CREATE_NO_WINDOW
CLASE_PANTALLA = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
NO_SE = "Todavía no se puede en este equipo."

# MiB de memoria de la tarjeta que pide cada nivel de dibujo y cada voz
UMBRAL_DIBUJOS = {"completa": 7680, "media": 5632, "liviana": 3584}
UMBRAL_VOZ = {"grande": 7680, "pequena": 3584}
RAM_MINIMA_MB = 15360
DISCO_MINIMO_MB = 30 * 1024
CC_MINIMA = 7.5  # GTX 16 / RTX 20 en adelante (el torch con CUDA 12.8 ya no corre en las anteriores)
NOMBRES = {"completa": "Completa", "media": "Media", "liviana": "Liviana", "grande": "Grande", "pequena": "Pequeña"}

_NVIDIA_VIEJA = re.compile(r"GTX\s*(9\d\d|10\d\d)|GT\s*\d{3,4}\b|Quadro\s*[KMP]\d|Tesla\s*[KMP]\d|TITAN\s*(X|Xp)\b", re.I)
_AMD_OFICIAL = re.compile(r"RX\s*90\d\d|RX\s*7900|PRO\s*W7[89]00|AI\s*PRO\s*R9700", re.I)
_AMD_QUIZA = re.compile(r"RX\s*6\d\d0|RX\s*7\d00", re.I)
_INTEGRADA = re.compile(r"Radeon\s*\(TM\)\s*Graphics|Radeon\s*Graphics|Radeon\s*Vega|Vega\s*\d+\s*Graphics|Radeon\s*\d{3}M\b|"
                        r"Intel\(R\)\s*(UHD|HD|Iris)|Intel\s*(UHD|HD|Iris)|Microsoft Basic", re.I)


@dataclass
class Tarjeta:
    marca: str            # nvidia | amd | intel | otra
    nombre: str
    vram_mb: int
    controlador: str | None
    cc: float | None      # capacidad de cómputo (solo NVIDIA)
    integrada: bool


@dataclass
class Equipo:
    sistema: str
    windows11: bool
    ram_mb: int
    disco_libre_mb: int
    tarjetas: list[Tarjeta] = field(default_factory=list)
    detectado: bool = True

    def dict(self) -> dict:
        return asdict(self)


# --- leer el equipo ------------------------------------------------------------------------------------------

def _marca(nombre: str) -> str:
    n = nombre.lower()
    if any(x in n for x in ("nvidia", "geforce", "quadro", "tesla")):
        return "nvidia"
    if "amd" in n or "radeon" in n:
        return "amd"
    if "intel" in n:
        return "intel"
    return "otra"


def _presentes() -> set[str] | None:
    """Las claves del registro («0000», «0001»…) de las tarjetas que están puestas ahora; None si Windows no lo dice."""
    import winreg
    clase = "{4d36e968-e325-11ce-bfc1-08002be10318}"
    try:
        cfgmgr, n = ctypes.WinDLL("cfgmgr32"), ctypes.c_ulong()
        cuales = 0x200 | 0x100   # CM_GETIDLIST_FILTER_CLASS | CM_GETIDLIST_FILTER_PRESENT
        if cfgmgr.CM_Get_Device_ID_List_SizeW(ctypes.byref(n), ctypes.c_wchar_p(clase), cuales):
            return None
        b = ctypes.create_unicode_buffer(n.value + 1)
        if cfgmgr.CM_Get_Device_ID_ListW(ctypes.c_wchar_p(clase), b, n, cuales):
            return None
        sal = set()
        for dispositivo in filter(None, b[:].split("\0")):
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Enum\{dispositivo}") as k:
                sal.add(winreg.QueryValueEx(k, "Driver")[0].rsplit("\\", 1)[-1])
        return sal or None
    except (OSError, AttributeError):
        return None


def _leer_registro() -> list[dict]:
    """Las tarjetas que Windows tiene anotadas. Nunca olvida las que se quitaron: se miran solo las que siguen puestas."""
    import winreg
    sal, presentes = [], _presentes()
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, CLASE_PANTALLA) as k:
        i = 0
        while True:
            try:
                sub = winreg.EnumKey(k, i)
            except OSError:
                break
            i += 1
            if not sub.isdigit() or (presentes is not None and sub not in presentes):
                continue
            try:
                with winreg.OpenKey(k, sub) as s:
                    d = {}
                    for nombre in ("DriverDesc", "HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize", "DriverVersion"):
                        try:
                            d[nombre] = winreg.QueryValueEx(s, nombre)[0]
                        except OSError:
                            pass
                    if d.get("DriverDesc"):
                        sal.append(d)
            except OSError:
                continue
    return sal


def _correr(args: list[str]) -> str | None:
    exe = shutil.which(args[0])
    if not exe:
        return None
    extra = {"creationflags": SIN_VENTANA} if sys.platform == "win32" else {}
    try:
        r = subprocess.run([exe, *args[1:]], capture_output=True, stdin=subprocess.DEVNULL, timeout=10, **extra)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None


def _bytes_a_int(v) -> int:
    if isinstance(v, (bytes, bytearray)):
        return int.from_bytes(v, "little")
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def _de_registro(d: dict) -> Tarjeta:
    nombre = str(d.get("DriverDesc") or "").strip()
    mem = _bytes_a_int(d.get("HardwareInformation.qwMemorySize")) or _bytes_a_int(d.get("HardwareInformation.MemorySize"))
    vram = mem // 2**20
    return Tarjeta(_marca(nombre), nombre, vram, str(d.get("DriverVersion") or "") or None, None,
                   bool(_INTEGRADA.search(nombre)) or vram < 1024)


def _nvidia_smi(correr) -> list[Tarjeta]:
    base = ["nvidia-smi", "--format=csv,noheader,nounits", "--query-gpu=name,memory.total"]
    out, con_cc = correr([*base[:2], base[2] + ",compute_cap,driver_version"]), True
    if not out:
        out, con_cc = correr([*base[:2], base[2] + ",driver_version"]), False
    sal = []
    for linea in (out or "").splitlines():
        partes = [p.strip() for p in linea.split(",")]
        if len(partes) < (4 if con_cc else 3) or not partes[0]:
            continue
        try:
            vram = int(float(partes[1]))
            cc = float(partes[2]) if con_cc else None
        except ValueError:
            continue
        sal.append(Tarjeta("nvidia", partes[0], vram, partes[-1] or None, cc, False))
    return sal


def _ram_mb() -> int:
    if sys.platform != "win32":
        try:
            import os
            return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**20
        except (ValueError, OSError, AttributeError):
            return 0

    class _Mem(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
    m = _Mem()
    m.dwLength = ctypes.sizeof(_Mem)
    return m.ullTotalPhys // 2**20 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else 0


def _disco_libre_mb(programa: Path) -> int:
    p = Path(programa)
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        return shutil.disk_usage(p).free // 2**20
    except OSError:
        return 0


def _sistema() -> tuple[str, bool]:
    if sys.platform != "win32":
        return platform.system() or sys.platform, False
    build = sys.getwindowsversion().build
    return ("Windows 11" if build >= 22000 else "Windows 10"), build >= 22000


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def detectar(programa: Path, leer_registro=None, correr=None) -> Equipo:
    """El equipo de esta persona. Nunca falla: si algo no se puede leer, queda fuera (y `detectado` lo dice)."""
    leer_registro, correr = leer_registro or _leer_registro, correr or _correr
    try:
        del_registro = [_de_registro(d) for d in leer_registro()]
    except Exception:  # registro ilegible o sin permiso: se sigue con lo que diga nvidia-smi
        del_registro = []
    try:
        nvidias = _nvidia_smi(correr)
    except Exception:
        nvidias = []
    vistas = {_norm(t.nombre) for t in nvidias}
    otras = ("otra", "nvidia") if nvidias else ("otra",)   # si nvidia-smi contesta, conoce todas las NVIDIA que hay
    tarjetas = nvidias + [t for t in del_registro if _norm(t.nombre) not in vistas and t.marca not in otras]
    sistema, w11 = _sistema()
    return Equipo(sistema, w11, _ram_mb(), _disco_libre_mb(programa), tarjetas, detectado=bool(tarjetas))


# --- recomendar ----------------------------------------------------------------------------------------------

def _gb(mb: int) -> int:
    return max(1, round(mb / 1024))


def _cc(t: Tarjeta) -> float | None:
    if t.cc is not None:
        return t.cc
    return 6.1 if _NVIDIA_VIEJA.search(t.nombre) else None


def _evaluar(t: Tarjeta, eq: Equipo) -> tuple[str | None, str]:
    """(estado, motivo): estado None si esta tarjeta no sirve; el motivo dice por qué."""
    if t.integrada:
        return None, f"tu {t.nombre} es una tarjeta integrada"
    if t.marca == "nvidia":
        cc = _cc(t)
        if cc is not None and cc < CC_MINIMA:
            return None, f"tu {t.nombre} es anterior a las GTX 16 / RTX 20"
        estado = "probado"
    elif t.marca == "amd":
        if not eq.windows11:
            return None, "con tarjetas AMD hace falta Windows 11"
        if _AMD_OFICIAL.search(t.nombre):
            estado = "sin_probar"
        elif _AMD_QUIZA.search(t.nombre):
            estado = "puede_fallar"
        else:
            return None, f"tu {t.nombre} no tiene soporte de AMD para esto (hace falta una RX 6000, 7000 o 9000)"
    else:
        return None, "hace falta una tarjeta NVIDIA o AMD"
    if t.vram_mb < UMBRAL_DIBUJOS["liviana"]:
        return None, f"tu {t.nombre} tiene {_gb(t.vram_mb)} GB y hacen falta al menos 4 GB"
    return estado, ""


def _nivel(vram_mb: int) -> tuple[str, str]:
    for n in ("completa", "media", "liviana"):
        if vram_mb >= UMBRAL_DIBUJOS[n]:
            return n, "grande" if n == "completa" else "pequena"
    raise ValueError("sin nivel")


def recomendar(eq: Equipo) -> dict:
    r = {"puede": False, "tarjeta": None, "marca": None, "vram_mb": None, "dibujos": None, "voz": None,
         "estado": "no", "motivo": "", "avisos": []}
    if eq.ram_mb and eq.ram_mb < RAM_MINIMA_MB:
        r["avisos"].append(f"Tienes {_gb(eq.ram_mb)} GB de RAM: con menos de 16 GB puede fallar.")
    if eq.disco_libre_mb < DISCO_MINIMO_MB:
        r["avisos"].append(f"Quedan {eq.disco_libre_mb // 1024} GB libres: hacen falta unos 30 GB para instalar todo.")
    if not eq.sistema.startswith("Windows"):
        r["motivo"] = f"{NO_SE} Esta versión es para Windows 10 y 11."
        return r
    if not eq.detectado:
        r["motivo"] = "No pude detectar tu tarjeta de video. Puedes elegir el nivel a mano en Ajustes."
        return r
    evaluadas = [(t, *_evaluar(t, eq)) for t in eq.tarjetas]
    sirven = sorted(((t, e) for t, e, _ in evaluadas if e), key=lambda x: (x[1] != "probado", -x[0].vram_mb))
    if not sirven:
        dedicadas = sorted((x for x in evaluadas if not x[0].integrada and x[0].marca in ("nvidia", "amd")),
                           key=lambda x: -x[0].vram_mb)
        por_que = dedicadas[0][2] if dedicadas else "hace falta una tarjeta NVIDIA (GTX 16 / RTX 20 o más nueva) o AMD compatible, con al menos 4 GB"
        r["motivo"] = f"{NO_SE} {por_que[0].upper()}{por_que[1:]}."
        return r
    t, estado = sirven[0]
    dibujos, voz = _nivel(t.vram_mb)
    if t.marca == "nvidia" and dibujos != "completa":
        estado = "sin_probar"  # se prueba limitando la memoria de una tarjeta grande (plan 4, Task 12)
    r.update(puede=True, tarjeta=t.nombre, marca=t.marca, vram_mb=t.vram_mb, dibujos=dibujos, voz=voz, estado=estado,
             motivo=f"Tu {t.nombre} tiene {_gb(t.vram_mb)} GB.")
    if estado == "puede_fallar":
        r["avisos"].append("Tu tarjeta AMD no está en la lista oficial de AMD: puede no funcionar.")
    elif estado == "sin_probar" and t.marca == "amd":
        r["avisos"].append("Las tarjetas AMD todavía no se han probado con este programa.")
    return r


def alcanza(eq: Equipo, dibujos: str, voz: str) -> list[str]:
    """Avisos si lo elegido pide más memoria de la que tiene la tarjeta recomendada."""
    r = recomendar(eq)
    if not r["puede"]:
        return []
    vram, avisos = r["vram_mb"], []
    for nivel, umbral in ((dibujos, UMBRAL_DIBUJOS), (voz, UMBRAL_VOZ)):
        if nivel in umbral and vram < umbral[nivel]:
            avisos.append(f"Tu tarjeta tiene {_gb(vram)} GB: con «{NOMBRES[nivel]}» puede quedarse sin memoria.")
    return avisos
