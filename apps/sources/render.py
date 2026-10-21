"""Страницы, которые собирает JavaScript в браузере (МГУ: msu.ru/entrance/pr-b-2025.php на SvelteKit).

Обычное скачивание получает пустую заготовку — <main></main> и скрипты, а таблицы баллов браузер
дорисовывает потом. Такие страницы открываем во встроенном браузере (Playwright + Chromium) и берём
готовый HTML. Браузер нужен только для таких страниц: остальные скачиваются как раньше, это в десятки
раз быстрее.

Playwright — необязательная зависимость: в Docker-образе он стоит, а если его нет, команда пишет,
как поставить, и продолжает без браузера.
"""
import re

from bs4 import BeautifulSoup

MIN_TEXT = 200  # меньше видимого текста на странице со скриптами — заготовка, которую дорисует браузер


def needs_browser(content):
    """Пустая заготовка: скрипты есть, а видимого текста почти нет."""
    if not content or content[:5] == b"%PDF-" or b"<script" not in content[:200_000]:
        return False
    soup = BeautifulSoup(content, "html.parser")
    for tag in soup(["script", "style", "noscript", "template"]):
        tag.decompose()
    return len(re.sub(r"\s+", " ", soup.get_text(" ")).strip()) < MIN_TEXT


class Browser:
    """Один браузер на весь обход: открыть страницу, дождаться, пока скрипты дорисуют, отдать HTML."""

    def __init__(self, log=lambda *_: None):
        self.log = log
        self._playwright = self._browser = None
        self.available = True

    def render(self, url, timeout=30):
        if not self.available:
            return None
        if self._browser is None:
            try:
                from playwright.sync_api import sync_playwright
            except ImportError:
                self.available = False
                self.log("Страница собирается скриптом, а встроенного браузера нет: "
                         "pip install playwright && python -m playwright install chromium")
                return None
            try:
                self._playwright = sync_playwright().start()
                self._browser = self._playwright.chromium.launch()
            except Exception as e:  # браузер не установлен или не запускается
                self.available = False
                self.log(f"Встроенный браузер не запустился: {str(e)[:200]}")
                return None
        page = self._browser.new_page()
        try:
            page.goto(url, wait_until="networkidle", timeout=timeout * 1000)
            return page.content().encode("utf-8")
        except Exception as e:
            self.log(f"Браузер не открыл {url}: {str(e)[:200]}")
            return None
        finally:
            page.close()

    def close(self):
        if self._browser is not None:
            self._browser.close()
        if self._playwright is not None:
            self._playwright.stop()
