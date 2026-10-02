"""Сбор новостей со всех включённых источников.

    python manage.py fetch_news                 # все включённые
    python manage.py fetch_news --university hse   # только один вуз (по slug)

Повторный запуск безопасен: уже сохранённые новости второй раз не появятся.
На сервере команду будет запускать cron, например раз в 3 часа.
"""
from django.core.management.base import BaseCommand

from apps.news import services
from apps.news.models import NewsSource


class Command(BaseCommand):
    help = "Собрать новости вузов из включённых источников"

    def add_arguments(self, parser):
        parser.add_argument("--university", help="slug вуза, например hse")

    def handle(self, *args, **options):
        sources = NewsSource.objects.filter(is_active=True)
        if options["university"]:
            sources = sources.filter(university__slug=options["university"])
        if not sources.exists():
            self.stdout.write(self.style.WARNING(
                "Нет включённых источников. Запусти find_news_sources или добавь их в админке."
            ))
            return

        found, new, errors = services.collect_all(sources, log=self.stdout.write)
        style = self.style.WARNING if errors else self.style.SUCCESS
        self.stdout.write(style(f"Итого: найдено {found}, новых {new}, источников с ошибкой {errors}"))
