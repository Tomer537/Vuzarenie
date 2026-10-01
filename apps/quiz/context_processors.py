"""Данные, которые нужны во всех шаблонах (подключено в settings.TEMPLATES)."""

THEMES = ("dark", "light")


def site(request):
    # Тема из cookie (её пишет static/js/theme.js). Первый заход — всегда тёмная.
    theme = request.COOKIES.get("theme")
    if theme not in THEMES:
        theme = "dark"
    return {"theme": theme}
