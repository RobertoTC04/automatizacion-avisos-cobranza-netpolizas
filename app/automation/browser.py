from time import perf_counter

from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page

from app.config import HEADLESS, TIMEOUT
from app.core.logger import logger


class BrowserManager:
    def __init__(self):
        self.playwright = None
        self.browser: Browser | None = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None

    def start(self) -> Page:
        logger.info("Iniciando Playwright...")
        total = perf_counter()

        t0 = perf_counter()
        self.playwright = sync_playwright().start()
        logger.info(f"[PERF] Playwright runtime: {perf_counter() - t0:.2f}s")

        t0 = perf_counter()
        self.browser = self.playwright.chromium.launch(headless=HEADLESS)
        logger.info(f"[PERF] Chromium launch: {perf_counter() - t0:.2f}s")

        t0 = perf_counter()
        self.context = self.browser.new_context(accept_downloads=True)
        logger.info(f"[PERF] Browser context: {perf_counter() - t0:.2f}s")

        t0 = perf_counter()
        self.page = self.context.new_page()
        self.page.set_default_timeout(TIMEOUT)
        logger.info(f"[PERF] New page: {perf_counter() - t0:.2f}s")

        logger.success(f"Navegador iniciado correctamente. Total={perf_counter() - total:.2f}s")
        return self.page

    def close(self):
        logger.info("Cerrando navegador...")
        total = perf_counter()

        if self.context:
            self.context.close()
        if self.browser:
            self.browser.close()
        if self.playwright:
            self.playwright.stop()

        logger.success(f"Navegador cerrado. Total={perf_counter() - total:.2f}s")
