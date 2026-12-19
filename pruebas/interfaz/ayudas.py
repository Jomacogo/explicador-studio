"""Ayudas de las pruebas de pantallas."""
import time

from conftest import DATOS

YAML_MINI = (DATOS / "guion_mini" / "guion.yaml").read_text("utf-8")


def _nuevo(pagina, tema: str = "Una casa en el mapa") -> None:
    pagina.get_by_label("Tema").fill(tema); pagina.get_by_role("button", name="Fronteras").click()
    pagina.get_by_role("button", name="Seguir con el guion").click()


def espera(condicion, seg: float = 5) -> None:
    limite = time.time() + seg
    while not condicion():
        assert time.time() < limite, "no se cumplió a tiempo"
        time.sleep(0.05)


def _hasta_dibujos_elegidos(pagina) -> None:
    """Nuevo video, guion mini revisado, dibujos hechos (el trabajo terminado) y el resto elegido al azar."""
    from playwright.sync_api import expect
    _nuevo(pagina); pagina.get_by_label("Guion").fill(YAML_MINI); pagina.get_by_role("button", name="Revisar el guion").click()
    pagina.get_by_role("button", name="Hacer los dibujos").click()
    expect(pagina.get_by_role("img", name="casa, semilla 11")).to_be_visible(timeout=20_000)
    expect(pagina.get_by_role("region", name="Avance del trabajo")).to_be_hidden(timeout=20_000)
    pagina.get_by_role("button", name="elegir el resto al azar").click()
    expect(pagina.get_by_role("button", name="Seguir con la voz")).to_be_enabled()


def _hasta_capturas(pagina) -> None:
    """Sigue con la voz y las capturas; termina con la primera captura del largo a la vista."""
    from playwright.sync_api import expect
    _hasta_dibujos_elegidos(pagina); pagina.get_by_role("button", name="Seguir con la voz").click()
    pagina.get_by_role("button", name="Grabar la voz").click()
    pagina.get_by_role("button", name="Seguir con la revisión").click(timeout=20_000)
    pagina.get_by_role("button", name="Hacer las capturas").click()
    expect(pagina.get_by_role("img", name="largo, plano 1, captura 1")).to_be_visible(timeout=20_000)
