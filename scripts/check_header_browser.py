"""Проверка шапки в браузере на запущенном сервере, без входа и изменения данных.

Отдельное окружение: pip install playwright; playwright install webkit chromium.
Запуск: python scripts/check_header_browser.py --browser webkit --base-url http://127.0.0.1:8000
Playwright WebKit проверяет движок, но не заменяет Safari на настоящем iPhone/Mac.
"""
import argparse
from urllib.parse import urlsplit


FRAMES = """async (y) => {
  const header = document.querySelector('.site-header');
  scrollTo({top:y, behavior:'instant'});
  const frames = [];
  for (let i = 0; i < 24; i++) {
    await new Promise(resolve => { requestAnimationFrame(resolve); setTimeout(resolve, 30); });
    frames.push(header.getBoundingClientRect().y);
  }
  return frames;
}"""


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def check(browser, base):
    for width in (375, 1440):
        for motion in ("no-preference", "reduce"):
            context = browser.new_context(viewport={"width": width, "height": 900}, reduced_motion=motion)
            try:
                # Старый флаг должен перестать влиять на обычный URL.
                context.add_init_script('sessionStorage.setItem("diag", "notrans layer")')
                origin = urlsplit(base)[:2]
                context.route("**/*", lambda route: route.continue_()
                              if urlsplit(route.request.url)[:2] == origin else route.abort())
                page = context.new_page()
                response = page.goto(base + "/guide/", wait_until="load")
                require(response.status == 200, "Инструкция должна открываться")
                page.evaluate("document.fonts.ready")
                require(page.locator("html").get_attribute("data-diag") is None,
                        "Сохранённый notrans не должен отключать обычную анимацию")
                header = page.locator(".site-header")
                height = header.bounding_box()["height"]
                require(page.locator("main").bounding_box()["y"] >= height,
                        "Шапка не должна перекрывать начало страницы")
                down = page.evaluate(FRAMES, 600)
                if width >= 600:
                    require(all(abs(y) < 0.5 for y in down), "На ПК шапка должна оставаться на месте")
                    up = page.evaluate(FRAMES, 100)
                    require(all(abs(y) < 0.5 for y in up), "Прокрутка вверх не должна сдвигать шапку ПК")
                    continue

                require(abs(down[-1] + height) < 0.5, "Шапка телефона должна скрываться на свою высоту")
                animated = any(-height + 0.5 < y < -0.5 for y in down)
                require(animated == (motion == "no-preference"), "Скрытие должно учитывать настройку движения")
                up = page.evaluate(FRAMES, 550)
                require(abs(up[-1]) < 0.5, "Заметная прокрутка вверх должна возвращать шапку")
                animated = any(-height + 0.5 < y < -0.5 for y in up)
                require(animated == (motion == "no-preference"), "Возврат должен учитывать настройку движения")

                page.locator(".burger").click()
                page.wait_for_function('document.querySelector("#nav-panel").classList.contains("is-open")')
                require(page.locator(".burger").evaluate("e => e === document.activeElement"),
                        "Открытие меню должно устанавливать фокус, в том числе в Safari")
                require(page.locator(".page").evaluate("e => e.inert"), "Открытое меню должно блокировать страницу")
                scroll = page.evaluate("scrollY")
                page.keyboard.press("Shift+Tab")
                require(page.evaluate('document.activeElement.closest("#nav-panel") !== null'),
                        "Клавиатурный фокус должен оставаться в меню")
                page.keyboard.press("Escape")
                page.wait_for_function('document.querySelector("#nav-panel").hidden')
                require(not page.locator(".page").evaluate("e => e.inert"), "Закрытие должно разблокировать страницу")
                require(page.evaluate("scrollY") == scroll, "Открытие/закрытие не должно менять прокрутку")
            finally:
                context.close()

    for width in (320, 600, 1440):
        context = browser.new_context(viewport={"width": width, "height": 900}, java_script_enabled=False)
        try:
            page = context.new_page()
            page.goto(base + "/guide/", wait_until="load")
            require(page.locator(".site-header__nav").is_visible(), "Навигация должна работать без JavaScript")
            require(page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Горизонтального переполнения быть не должно")
        finally:
            context.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--browser", choices=("webkit", "chromium", "firefox"), default="webkit")
    args = parser.parse_args()
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = getattr(playwright, args.browser).launch()
        try:
            check(browser, args.base_url.rstrip("/"))
        finally:
            browser.close()
    print(f"Header checks passed: {args.browser}")


if __name__ == "__main__":
    main()
