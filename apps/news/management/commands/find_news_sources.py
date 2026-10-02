"""Ищет RSS-ленты на сайтах вузов и заводит найденные как источники.

    python manage.py find_news_sources            # вузы, у которых ещё нет источника
    python manage.py find_news_sources --university hse

Найденные источники создаются ВЫКЛЮЧЕННЫМИ: сначала глянь в админке
(действие «Пробный разбор»), что это правда новости, потом включи.
Где RSS не нашёлся — источник придётся завести руками как HTML-страницу.
"""
from django.core.management.base import BaseCommand

from apps.catalog.models import University
from apps.news import services
from apps.news.models import NewsSource


class Command(BaseCommand):
    help = "Найти RSS-ленты новостей на сайтах вузов"

    def add_arguments(self, parser):
        parser.add_argument("--university", help="slug вуза, например hse")

    def handle(self, *args, **options):
        universities = University.objects.exclude(website="")
        if options["university"]:
            universities = universities.filter(slug=options["university"])
        else:
            universities = universities.filter(news_sources__isnull=True)

        found = 0
        for uni in universities:
            self.stdout.write(f"{uni.short_name or uni.name}: ищу… ", ending="")
            self.stdout.flush()
            url = services.discover_feed(uni.website)
            if not url:
                self.stdout.write(self.style.WARNING("RSS не найден — нужен HTML-источник"))
                continue
            _, created = NewsSource.objects.get_or_create(
                url=url, defaults={"university": uni, "kind": NewsSource.Kind.RSS},
            )
            found += 1
            self.stdout.write(self.style.SUCCESS(f"{url}" + ("" if created else " (уже был)")))

        self.stdout.write(f"Найдено лент: {found}. Проверь их в админке и включи.")
