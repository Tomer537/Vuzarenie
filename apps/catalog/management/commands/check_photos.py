"""Перепроверить уже собранные фото вузов: какие не загружаются, какие снова открылись.

    python manage.py check_photos                         # все фото с галочкой «Показывать»
    python manage.py check_photos --university hse        # только один вуз (по slug)
    python manage.py check_photos --only-unchecked        # только те, что ещё ни разу не проверяли

Фото-ссылка (файла нет): Яндекс спрашивается заново, с паузой между запросами. Рабочее — обновляются
адрес (самый большой размер, что отдался) и размеры; битое — ставится «Не загружается», на сайт оно не попадает.
Скачанное фото (файл в media/): проверяется файл на диске, к Яндексу не ходим; пустые размеры заполняются из файла.
Фото со снятой галочкой «Показывать» не проверяются — на сайте их всё равно нет.
Капча — команда останавливается и пишет, сколько успела. Запускать повторно безопасно.
"""
import requests
from django.core.management.base import BaseCommand

from apps.catalog import photos
from apps.catalog.models import UniversityPhoto
from apps.catalog.yandex_photos import CaptchaError, YandexError

UPDATE_FIELDS = ["is_broken", "source_url", "width", "height", "checked_at"]


class Command(BaseCommand):
    help = "Перепроверить собранные фото вузов: битые прячутся, размеры заполняются"

    def add_arguments(self, parser):
        parser.add_argument("--university", help="slug вуза, например hse")
        parser.add_argument("--only-unchecked", action="store_true", help="только фото, которые ещё не проверяли")

    def handle(self, *args, **options):
        queryset = UniversityPhoto.objects.filter(is_visible=True).select_related("university")
        if options["university"]:
            queryset = queryset.filter(university__slug=options["university"])
        if options["only_unchecked"]:
            queryset = queryset.filter(checked_at__isnull=True)
        total = queryset.count()
        if not total:
            self.stdout.write(self.style.WARNING("Нечего проверять: подходящих фото нет."))
            return

        session = requests.Session()
        checked, broken, fixed, errors = 0, 0, 0, 0
        university = None
        for photo in queryset:
            if photo.university != university:
                university = photo.university
                self.stdout.write(f"{university.short_name or university.name}:")
            was_broken = photo.is_broken
            try:
                photos.check_photo(photo, session)
            except CaptchaError as error:
                self.stdout.write(self.style.ERROR(f"  {error}"))
                self.stdout.write(self.style.WARNING(f"Остановился на капче: проверено {checked} из {total}"))
                errors += 1
                break  # после капчи Яндекс не ответит и остальным — останавливаемся
            except YandexError as error:
                self.stdout.write(self.style.ERROR(f"  фото {photo.position}: {error}"))
                errors += 1
                continue
            photo.save(update_fields=UPDATE_FIELDS)
            checked += 1
            if photo.is_broken:
                broken += 1
                if not was_broken:
                    self.stdout.write(f"  фото {photo.position}: не загружается — скрыто с сайта")
            elif was_broken:
                fixed += 1
                self.stdout.write(f"  фото {photo.position}: снова открывается — вернулось на сайт")

        style = self.style.WARNING if errors else self.style.SUCCESS
        self.stdout.write(style(f"Проверено: {checked}, битых: {broken}, исправлено: {fixed}, ошибок: {errors}"))
