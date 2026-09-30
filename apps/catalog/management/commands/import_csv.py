"""Импорт вузов и направлений из CSV.

    python manage.py import_csv data/universities.csv data/directions.csv

Тип файла определяется по заголовку:
- вузы:        slug, short_name, name, city, website [, description]
- направления: code, name [, level, group]
- программы:   university, direction, name, study_form, duration_years, tuition_fee, url [, checked_at]

Записи ищутся по slug (вузы), code (направления) и тройке
«вуз + направление + название» (программы): новые создаются,
существующие обновляются, дублей не появляется. Можно запускать повторно.
Вузы и направления из файла программ должны уже быть в базе.
"""
import csv
from datetime import date
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import Direction, Program, University

UNIVERSITY_FIELDS = ["short_name", "name", "city", "website", "description"]


class Command(BaseCommand):
    help = "Импорт вузов и направлений из CSV (повторный запуск обновляет данные)"

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+", help="Пути к CSV-файлам")

    def handle(self, *args, **options):
        for path in options["files"]:
            path = Path(path)
            if not path.exists():
                raise CommandError(f"Файл не найден: {path}")

            with path.open(encoding="utf-8-sig", newline="") as f:  # -sig: переживёт BOM из Excel
                rows = list(csv.DictReader(f))
            if not rows:
                self.stdout.write(self.style.WARNING(f"{path}: пустой файл"))
                continue

            columns = set(rows[0])
            if {"university", "direction", "name"} <= columns:
                created, updated = self.import_programs(rows)
            elif {"slug", "name", "city"} <= columns:
                created, updated = self.import_universities(rows)
            elif {"code", "name"} <= columns:
                created, updated = self.import_directions(rows)
            else:
                raise CommandError(f"{path}: не понимаю столбцы {sorted(columns)}")

            self.stdout.write(self.style.SUCCESS(
                f"{path}: создано {created}, обновлено {updated}"
            ))

    @transaction.atomic  # ошибка в одной строке — не сохраняется ничего из файла
    def import_universities(self, rows):
        created = updated = 0
        for row in rows:
            defaults = {
                field: (row.get(field) or "").strip()
                for field in UNIVERSITY_FIELDS
                if field in row  # описание не затираем, если столбца нет
            }
            _, is_new = University.objects.update_or_create(
                slug=row["slug"].strip(), defaults=defaults,
            )
            created += is_new
            updated += not is_new
        return created, updated

    @transaction.atomic
    def import_directions(self, rows):
        created = updated = 0
        for row in rows:
            _, is_new = Direction.objects.update_or_create(
                code=row["code"].strip(), defaults={"name": row["name"].strip()},
            )
            created += is_new
            updated += not is_new
        return created, updated

    @transaction.atomic
    def import_programs(self, rows):
        universities = {u.slug: u for u in University.objects.all()}
        directions = {d.code: d for d in Direction.objects.all()}
        forms = {value for value, _ in Program.StudyForm.choices}

        created = updated = 0
        for line, row in enumerate(rows, start=2):  # 1 — заголовок
            slug, code = row["university"].strip(), row["direction"].strip()
            if slug not in universities:
                raise CommandError(f"строка {line}: вуза {slug} нет в базе, сначала импортируйте вузы")
            if code not in directions:
                raise CommandError(f"строка {line}: направления {code} нет в базе, сначала импортируйте направления")
            form = (row.get("study_form") or "full").strip()
            if form not in forms:
                raise CommandError(f"строка {line}: форма обучения {form!r}, ожидается одна из {sorted(forms)}")

            _, is_new = Program.objects.update_or_create(
                university=universities[slug],
                direction=directions[code],
                name=row["name"].strip(),
                defaults={
                    "study_form": form,
                    "duration_years": _int_or_none(row.get("duration_years")),
                    "tuition_fee": _int_or_none(row.get("tuition_fee")),
                    "url": (row.get("url") or "").strip(),
                    "checked_at": date.fromisoformat(row["checked_at"]) if row.get("checked_at") else None,
                },
            )
            created += is_new
            updated += not is_new
        return created, updated


def _int_or_none(value):
    value = (value or "").strip().replace(" ", "")
    return int(value) if value else None
