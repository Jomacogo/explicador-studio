"""Detectar la tarjeta por su memoria y recomendar un nivel (sin ventanas, sin tocar nada)."""
import sys

import pytest

from app import equipo
from app.equipo import Equipo, Tarjeta, alcanza, detectar, recomendar

NO_SE = "Todavía no se puede en este equipo."


def _eq(windows11=True, ram_mb=32768, disco_libre_mb=200_000, tarjetas=(), detectado=True):
    return Equipo("Windows 11" if windows11 else "Windows 10", windows11, ram_mb, disco_libre_mb, list(tarjetas), detectado)


def test_nvidia_8gb_moderna_completa_probada():
    r = recomendar(_eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce RTX 4060 Ti", 8188, "617.14", 8.9, False)]))
    assert (r["dibujos"], r["voz"], r["estado"], r["puede"]) == ("completa", "grande", "probado", True)
    assert r["tarjeta"] == "NVIDIA GeForce RTX 4060 Ti" and r["marca"] == "nvidia" and r["vram_mb"] == 8188


def test_nvidia_vieja_no_aunque_tenga_memoria():
    r = recomendar(_eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce GTX 1060 6GB", 6144, "560.0", 6.1, False)]))
    assert not r["puede"] and r["motivo"].startswith(NO_SE) and r["dibujos"] is None


def test_cc_desconocida_se_deduce_del_nombre():
    assert not recomendar(_eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce GTX 1080", 8192, "560.0", None, False)]))["puede"]
    assert recomendar(_eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce GTX 1660 SUPER", 6144, "560.0", None, False)]))["puede"]


def test_niveles_por_memoria():
    for mb, dib, voz in ((6144, "media", "pequena"), (4096, "liviana", "pequena"), (12288, "completa", "grande")):
        r = recomendar(_eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce RTX 3050", mb, "560.0", 8.6, False)]))
        assert (r["dibujos"], r["voz"]) == (dib, voz)
    r = recomendar(_eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce GTX 1650", 3072, "560.0", 7.5, False)]))
    assert not r["puede"] and r["motivo"].startswith(NO_SE)


def test_amd_oficial_sin_probar_y_otra_puede_fallar():
    r = recomendar(_eq(tarjetas=[Tarjeta("amd", "AMD Radeon RX 7900 XTX", 24560, "32.0.31019", None, False)]))
    assert (r["dibujos"], r["estado"], r["marca"]) == ("completa", "sin_probar", "amd")
    r = recomendar(_eq(tarjetas=[Tarjeta("amd", "AMD Radeon RX 6700 XT", 12272, "32.0.31019", None, False)]))
    assert r["estado"] == "puede_fallar" and r["puede"] and r["avisos"]
    r = recomendar(_eq(tarjetas=[Tarjeta("amd", "AMD Radeon RX 580 Series", 8192, "31.0", None, False)]))
    assert not r["puede"]


def test_amd_en_windows_10_no():
    r = recomendar(_eq(windows11=False, tarjetas=[Tarjeta("amd", "AMD Radeon RX 9070 XT", 16304, "32.0", None, False)]))
    assert not r["puede"] and "Windows 11" in r["motivo"]


def test_portatil_elige_la_dedicada():
    r = recomendar(_eq(tarjetas=[Tarjeta("amd", "AMD Radeon(TM) Graphics", 512, "31.0", None, True),
                                 Tarjeta("nvidia", "NVIDIA GeForce RTX 4070 Laptop GPU", 8188, "560.0", 8.9, False)]))
    assert r["tarjeta"] == "NVIDIA GeForce RTX 4070 Laptop GPU" and r["dibujos"] == "completa"


def test_sin_detectar_deja_elegir_a_mano():
    r = recomendar(_eq(detectado=False, tarjetas=[]))
    assert not r["puede"] and "elegir" in r["motivo"].lower()


def test_solo_integrada_no():
    r = recomendar(_eq(tarjetas=[Tarjeta("intel", "Intel(R) UHD Graphics 770", 128, "31.0", None, True)]))
    assert not r["puede"] and r["motivo"].startswith(NO_SE)


def test_poca_ram_y_poco_disco_avisan():
    r = recomendar(_eq(ram_mb=8000, disco_libre_mb=20000, tarjetas=[Tarjeta("nvidia", "RTX 4060", 8188, "560", 8.9, False)]))
    assert any("16 GB" in a for a in r["avisos"]) and any("30 GB" in a for a in r["avisos"])


def test_alcanza_avisa_si_se_elige_de_mas():
    eq = _eq(tarjetas=[Tarjeta("nvidia", "NVIDIA GeForce RTX 2060", 6144, "560.0", 7.5, False)])
    assert alcanza(eq, "media", "pequena") == []
    avisos = alcanza(eq, "completa", "grande")
    assert len(avisos) == 2 and all("6 GB" in a for a in avisos) and "Completa" in avisos[0] and "Grande" in avisos[1]
    assert any("Grande" in a for a in alcanza(_eq(tarjetas=[Tarjeta("nvidia", "RTX 3050", 4096, "560", 8.6, False)]), "liviana", "grande"))
    # medido: con 6 GB de verdad la voz Grande se queda sin memoria
    assert any("Grande" in a for a in alcanza(_eq(tarjetas=[Tarjeta("nvidia", "RTX 2060", 6144, "560", 7.5, False)]), "media", "grande"))


def test_detectar_lee_memoria_real_del_registro(tmp_path):
    reg = lambda: [{"DriverDesc": "AMD Radeon RX 7800 XT", "HardwareInformation.qwMemorySize": 17163091968, "DriverVersion": "32.0"},
                   {"DriverDesc": "Microsoft Basic Display Adapter", "DriverVersion": "10.0"}]
    eq = detectar(tmp_path, leer_registro=reg, correr=lambda *a: None)
    assert eq.tarjetas[0].marca == "amd" and eq.tarjetas[0].vram_mb == 16368 and eq.detectado
    assert eq.ram_mb > 0 and eq.disco_libre_mb > 0


def test_detectar_usa_nvidia_smi_para_cc(tmp_path):
    reg = lambda: [{"DriverDesc": "NVIDIA GeForce RTX 4060 Ti", "HardwareInformation.qwMemorySize": 8585740288, "DriverVersion": "32.0.15.6714"}]
    eq = detectar(tmp_path, leer_registro=reg, correr=lambda *a: "NVIDIA GeForce RTX 4060 Ti, 8188, 8.9, 617.14\n")
    assert len(eq.tarjetas) == 1 and eq.tarjetas[0].cc == 8.9 and eq.tarjetas[0].vram_mb == 8188
    assert eq.tarjetas[0].controlador == "617.14"


def test_detectar_sin_nada_no_revienta(tmp_path):
    def roto():
        raise OSError("denegado")
    eq = detectar(tmp_path / "no" / "existe", leer_registro=roto, correr=lambda *a: None)
    assert eq.tarjetas == [] and eq.detectado is False


def test_nvidia_smi_sin_compute_cap(tmp_path):
    salidas = iter([None, "NVIDIA GeForce GTX 1080, 8192, 560.94\n"])
    eq = detectar(tmp_path, leer_registro=lambda: [], correr=lambda *a: next(salidas))
    assert eq.tarjetas[0].cc is None and eq.tarjetas[0].vram_mb == 8192
    assert not recomendar(eq)["puede"]


# --- tarjetas que ya no están en el PC -----------------------------------------------------------------------

def _registro(*tarjetas):
    return lambda: [{"DriverDesc": n, "HardwareInformation.qwMemorySize": gb * 2**30, "DriverVersion": "1"} for n, gb in tarjetas]


def test_una_nvidia_retirada_no_cuenta(tmp_path):
    """Windows guarda en el registro las tarjetas que ya se quitaron: nvidia-smi solo ve las de verdad."""
    eq = detectar(tmp_path, leer_registro=_registro(("NVIDIA GeForce RTX 3090", 24), ("NVIDIA GeForce RTX 4060", 8), ("AMD Radeon RX 7900 XT", 20)),
                  correr=lambda a: "NVIDIA GeForce RTX 4060, 8188, 8.9, 591.1\n")
    assert [t.nombre for t in eq.tarjetas] == ["NVIDIA GeForce RTX 4060", "AMD Radeon RX 7900 XT"]


@pytest.mark.skipif(sys.platform != "win32", reason="registro de Windows")
def test_del_registro_solo_las_que_estan_puestas(monkeypatch):
    todas = equipo._leer_registro()
    monkeypatch.setattr(equipo, "_presentes", lambda: {"9998"})
    assert equipo._leer_registro() == []
    monkeypatch.setattr(equipo, "_presentes", lambda: None)   # si Windows no contesta, valen todas
    assert len(equipo._leer_registro()) >= len(todas)


@pytest.mark.skipif(sys.platform != "win32", reason="registro de Windows")
def test_presentes_son_claves_del_registro():
    p = equipo._presentes()
    assert p is None or all(x.isdigit() and len(x) == 4 for x in p)
