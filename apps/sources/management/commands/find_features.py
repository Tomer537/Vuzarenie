"""Ищет в документе вуза особенности конкурсов: допуск к гостайне (ограничение выезда), военный учебный центр
или военная кафедра, обязательный медосмотр, целевое обучение, двойной диплом, программы с зарубежными вузами. Без ИИ: по словам (правила — apps/sources/features.py).

    python manage.py find_features bmstu https://…/pravila_priema_2026.pdf --dry-run
    python manage.py find_features bmstu https://…/pravila_priema_2026.pdf
    python manage.py find_features bmstu https://…/pravila.pdf --file pravila.pdf   # файл уже скачан

Ссылка на документ обязательна даже с --file: у каждой найденной особенности должен быть источник.

Что делает: находит фразу, берёт рядом коды направлений («10.05.01») и отмечает все конкурсы вуза
с этими направлениями: особенность + дословная цитата + страница, статус «На проверке».
Дальше человек в админке («Сбор данных» → «Особенности конкурсов») читает цитату и подтверждает
или отклоняет. Подтверждённое и отклонённое повторный запуск не трогает.
Фразы без кодов направлений (например, «в университете есть военный учебный центр») печатаются —
их привязать можно только руками.
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import Program, University
from apps.sources import features
from apps.sources.models import Feature, ProgramFeature


class Command(BaseCommand):
    help = "Найти в документе вуза особенности конкурсов (гостайна, ВУЦ, медосмотр, целевое, двойной диплом, зарубежные программы)"

    def add_arguments(self, parser):
        parser.add_argument("university", help="slug вуза, например bmstu")
        parser.add_argument("url", help="Ссылка на документ (источник)")
        parser.add_argument("--file", help="Документ уже скачан (PDF или HTML)")
        parser.add_argument("--dry-run", action="store_true", help="Только показать найденное")

    def handle(self, *args, **options):
        university = University.objects.filter(slug=options["university"]).first()
        if university is None:
            raise CommandError(f"Вуза «{options['university']}» нет в базе")
        if not options["url"].startswith(("http://", "https://")):
            raise CommandError("Вторым аргументом нужна ссылка на документ: https://…")
        known = {f.code: f for f in Feature.objects.all()}
        missing = set(features.RULES) - set(known)
        if missing:
            raise CommandError(f"В справочнике нет особенностей {', '.join(sorted(missing))}: python manage.py migrate")

        content = self.load(options)
        try:
            pages = features.document_pages(content, options["file"] or options["url"])
        except ValueError as e:
            raise CommandError(f"Документ не прочитан: {e}")
        candidates = features.find(pages)

        programs = {}
        for program in Program.objects.filter(university=university).select_related("direction"):
            programs.setdefault(program.direction.code, []).append(program)

        added, kept, without_codes, unknown_codes = 0, 0, [], set()
        with transaction.atomic():
            for c in candidates:
                feature = known[c["feature"]]
                if not c["codes"]:
                    without_codes.append(c)
                    continue
                for code in c["codes"]:
                    if code not in programs:
                        unknown_codes.add(code)
                    for program in programs.get(code, []):
                        pf = ProgramFeature.objects.filter(program=program, feature=feature).first()
                        if pf is not None and pf.status != ProgramFeature.Status.PENDING:
                            kept += 1  # человек уже решил — не трогаем
                            continue
                        ProgramFeature.objects.update_or_create(
                            program=program, feature=feature,
                            defaults={
                                "quote": c["quote"], "location": c["location"], "source_url": options["url"],
                                "checked_at": date.today(), "status": ProgramFeature.Status.PENDING,
                            },
                        )
                        added += 1
                        self.stdout.write(f"  {feature.name}: {program.direction.code} {program.department_code or program.name} ({c['location']})")
            if options["dry_run"]:
                transaction.set_rollback(True)

        self.stdout.write(self.style.SUCCESS(
            f"Найдено мест в документе: {len(candidates)}. На проверку: {added}, уже решено человеком: {kept}."
        ))
        if unknown_codes:
            self.stdout.write(self.style.WARNING(
                f"Коды из документа, которых нет среди конкурсов вуза: {', '.join(sorted(unknown_codes))}"
            ))
        if without_codes:
            self.stdout.write(self.style.WARNING(f"\nНайдено без кодов направлений — привязать руками ({len(without_codes)}):"))
            for c in without_codes:
                quote = " ".join(c["quote"].split())[:300]
                self.stdout.write(f"  [{known[c['feature']].name}, {c['location'] or 'документ'}] {quote}")
        if options["dry_run"]:
            self.stdout.write(self.style.WARNING("ПРОВЕРКА: ничего не сохранено."))

    def load(self, options):
        if options["file"]:
            try:
                with open(options["file"], "rb") as f:
                    return f.read()
            except OSError as e:
                raise CommandError(f"Не открылся файл: {e}")
        from apps.news.services import FetchError, fetch
        try:
            return fetch(options["url"])
        except FetchError as e:
            raise CommandError(f"Не скачалось: {e}. Скачайте документ и передайте --file")
