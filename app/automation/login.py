from app.config import NETPOLIZAS_USER, NETPOLIZAS_PASSWORD
from app.core.logger import logger


def login(page):
    logger.info("Iniciando sesión en NetPólizas...")

    page.get_by_role("button", name="Iniciar sesión").click()

    login_form = page.locator("#login")

    login_form.locator("#email").fill(NETPOLIZAS_USER)
    login_form.locator("#password").fill(NETPOLIZAS_PASSWORD)

    login_form.get_by_role("button", name="Entrar").click()

    page.wait_for_load_state("networkidle")

    logger.success("Login ejecutado correctamente.")