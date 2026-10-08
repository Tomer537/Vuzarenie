"""Данные, которые нужны во всех шаблонах (подключено в settings.TEMPLATES)."""
from django.conf import settings

THEMES = ("dark", "light")


def site(request):
    # Тема из cookie (её пишет static/js/theme.js). Первый заход — всегда тёмная.
    theme = request.COOKIES.get("theme")
    if theme not in THEMES:
        theme = "dark"
    # TODO: удалить diag_enabled после проверки дёргания шапки в Safari (templates/includes/_diag.html): только при DEBUG
    return {
        "theme": theme,
        "diag_enabled": settings.DEBUG,
        "google_verification": settings.GOOGLE_SITE_VERIFICATION,
        "yandex_verification": settings.YANDEX_VERIFICATION,
    }
