"""Для поисковиков: robots.txt, sitemap.xml и иконки сайта.

    /robots.txt   — что не нужно индексировать (кабинет, вход, админка, служебные адреса) и где карта сайта
    /sitemap.xml  — главные страницы и страница каждого вуза (новый вуз в админке попадает сюда сам)
    /favicon.ico, /apple-touch-icon.png — поисковики и Safari просят их по этим адресам, не читая <head>

Мета-теги (описание, canonical, Open Graph) — в templates/base.html.
"""
from django.conf import settings
from django.contrib.sitemaps import Sitemap
from django.http import FileResponse, Http404, HttpResponse
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

from .models import University

# Пути, которые поисковикам не нужны: личное, формы входа и действия (они только для залогиненных или меняют данные).
# Страницы с фильтрами подбора (/podbor/?areas=…) тоже закрыты: их бесконечно много, а смысл один — сам /podbor/.
DISALLOW = [
    "/admin/",
    "/login/",
    "/logout/",
    "/register/",
    "/password/",
    "/profile/",
    "/exams/",
    "/test/answer/",
    "/test/restart/",
    "/test/result/",
    "/program/",
    "/comments/",
    "/university/*/like/",
    "/university/*/comment/",
    "/podbor/?",
]


class StaticPagesSitemap(Sitemap):
    """Страницы без параметров: сначала то, с чего человек приходит из поиска."""

    changefreq = "weekly"
    PAGES = {  # имя адреса → важность (от 0 до 1)
        "home": 1.0,
        "feed": 0.9,
        "podbor": 0.9,
        "quiz": 0.7,
        "guide": 0.6,
        "about": 0.3,
        "privacy": 0.2,
        "terms": 0.2,
    }

    def items(self):
        return list(self.PAGES)

    def location(self, name):
        return reverse(name)

    def priority(self, name):
        return self.PAGES[name]


class UniversitySitemap(Sitemap):
    changefreq = "weekly"
    priority = 0.8

    def items(self):
        return University.objects.order_by("slug")

    def location(self, university):
        return reverse("university_detail", args=[university.slug])


sitemaps = {"pages": StaticPagesSitemap, "universities": UniversitySitemap}


@require_safe
@cache_control(max_age=3600, public=True)
def robots_txt(request):
    lines = ["User-agent: *", *(f"Disallow: {path}" for path in DISALLOW), ""]
    # Полный адрес карты сайта; за Caddy схема приходит https из заголовка X-Forwarded-Proto
    lines.append(f"Sitemap: {request.build_absolute_uri(reverse('sitemap'))}")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")


ICONS = {
    "favicon.ico": "image/x-icon",
    "apple-touch-icon.png": "image/png",
    "apple-touch-icon-precomposed.png": "image/png",
}


@require_safe
@cache_control(max_age=7 * 24 * 3600, public=True)
def site_icon(request, name):
    """Иконка по «старому» адресу в корне сайта; сами файлы лежат в static/img."""
    if name not in ICONS:
        raise Http404
    source = "favicon.ico" if name == "favicon.ico" else "apple-touch-icon.png"
    path = settings.BASE_DIR / "static" / "img" / source
    if not path.exists():
        raise Http404
    return FileResponse(open(path, "rb"), content_type=ICONS[name])
