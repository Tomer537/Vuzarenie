"""Собрать фото вузов с Яндекс Карт.

Два режима:
- links    — сохраняются только ссылки: картинки грузятся прямо с Яндекса, у нас ничего не лежит;
- download — файлы скачиваются в media/ (уменьшенные, WebP) — не пропадут, если Яндекс уберёт фото.
Режим по умолчанию — PHOTOS_MODE в .env, меняется командой photos_mode. Разово — флагами ниже.

    python manage.py fetch_photos                     # все вузы, у которых заполнена ссылка
    python manage.py fetch_photos --university hse    # только один вуз (по slug)
    python manage.py fetch_photos --limit 12          # до 12 фото на вуз (по умолчанию 8)
    python manage.py fetch_photos --download          # в этот раз скачать файлы
    python manage.py fetch_photos --links             # в этот раз только ссылки

Ссылка на организацию — в админке вуза, поле «Организация на Яндекс Картах».
Повторный запуск безопасен: уже скачанные фото второй раз не появятся,
команда только докачивает, если видимых фото меньше --limit.
Каждое новое фото сразу проверяется: битое или мелкое сохраняется с «Не загружается»,
на сайт не попадает и в --limit не считается. Перепроверить уже собранные — check_photos.
"""
from django.conf import settings
from django.core.management.base import BaseCommand

from apps.catalog import photos
from apps.catalog.models import University
from apps.catalog.yandex_photos import CaptchaError, YandexError


class Command(BaseCommand):
    help = "Собрать фото вузов с Яндекс Карт (ссылки или файлы)"

    def add_arguments(self, parser):
        parser.add_argument("--university", help="slug вуза, например hse")
        parser.add_argument("--limit", type=int, default=8, help="сколько фото держать у вуза (по умолчанию 8)")
        # Без флага режим берётся из настроек (PHOTOS_MODE); два флага сразу argparse не пустит
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--download", dest="mode", action="store_const", const="download",
                          help="в этот раз скачать файлы в media/")
        mode.add_argument("--links", dest="mode", action="store_const", const="links",
                          help="в этот раз сохранить только ссылки")

    def handle(self, *args, **options):
        universities = University.objects.exclude(yandex_maps_url="")
        if options["university"]:
            universities = universities.filter(slug=options["university"])
        if not universities.exists():
            self.stdout.write(self.style.WARNING(
                "Нет вузов со ссылкой на Яндекс Карты. Заполни поле в админке вуза."
            ))
            return

        mode = options["mode"] or settings.PHOTOS_MODE
        self.stdout.write(f"Режим: {'скачиваю файлы' if mode == 'download' else 'только ссылки'}")

        total, total_broken, errors = 0, 0, 0
        for university in universities:
            self.stdout.write(f"{university.short_name or university.name}:")
            try:
                new, broken = photos.collect_for(
                    university, options["limit"], download=(mode == "download"), log=self.stdout.write,
                )
            except CaptchaError as error:
                self.stdout.write(self.style.ERROR(f"  {error}"))
                errors += 1
                break  # после капчи Яндекс не ответит и остальным — останавливаемся
            except YandexError as error:
                self.stdout.write(self.style.ERROR(f"  {error}"))
                errors += 1
                continue
            self.stdout.write(f"  новых фото: {new}" + (f", не загружаются: {broken}" if broken else ""))
            total += new
            total_broken += broken

        style = self.style.WARNING if errors else self.style.SUCCESS
        self.stdout.write(style(f"Итого новых фото: {total}, не загружаются: {total_broken}, вузов с ошибкой: {errors}"))
