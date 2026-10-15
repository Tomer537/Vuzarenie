"""Данные, которые нужны во всех шаблонах (подключено в settings.TEMPLATES)."""
from django.conf import settings

from apps.scores.services import latest_year

THEMES = ("dark", "light")


def site(request):
    # Тема из cookie (её пишет static/js/theme.js). Первый заход — всегда тёмная.
    theme = request.COOKIES.get("theme")
    if theme not in THEMES:
        theme = "dark"
    # TODO: удалить diag_enabled после проверки дёргания шапки в Safari (templates/includes/_diag.html): только при DEBUG
    return {
        "theme": theme,
        # Год проходных в подвале. Функцией, а не числом: шаблон вызовет её только там, где год выводится
        # (кэш на час, apps.scores.services.latest_year). Не scores_year: так называется год на странице вуза
        "footer_year": latest_year,
        "diag_enabled": settings.DEBUG,
        "google_verification": settings.GOOGLE_SITE_VERIFICATION,
        "yandex_verification": settings.YANDEX_VERIFICATION,
    }
