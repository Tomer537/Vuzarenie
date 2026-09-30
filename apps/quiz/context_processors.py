"""Данные, которые нужны во всех шаблонах (подключено в settings.TEMPLATES)."""
from . import services

THEMES = ("dark", "light")


def site(request):
    # Тема из cookie (её пишет static/js/theme.js). Первый заход — всегда тёмная.
    theme = request.COOKIES.get("theme")
    if theme not in THEMES:
        theme = "dark"

    return {
        "theme": theme,
        # Код главного типа для <html data-interest="…"> или None, если теста не было
        "interest_code": services.main_type_code(services.get_scores(request)),
    }
