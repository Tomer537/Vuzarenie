"""Одна команда на вуз: обойти сайт (vuz_scan) и загрузить найденное в базу (import_scan).

    python manage.py collect mgu                 # сайт и страница приёма — из базы и списка ниже
    python manage.py collect mgu --dry-run       # показать, что изменится, ничего не сохранять
    python manage.py collect newvuz --site newvuz.ru --start https://abit.newvuz.ru/

Сайт берётся из карточки вуза (поле «Сайт»). Страницу приёмной комиссии, если она на отдельном
сайте, команда знает для разобранных вузов; для нового вуза её можно указать через --start.
"""
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import University

# Сайты приёмных комиссий: отсюда обход идёт первым (там баллы, испытания, места)
START = {
    "bmstu": ["https://bmstu.ru/bachelor/previous_points"],
    "mipt": ["https://pk.mipt.ru/bachelor/"],
    "spbu": ["https://abiturient.spbu.ru/programs/bakalavriat/"],
    "hse": ["https://ba.hse.ru/"],
    "itmo": ["https://abit.itmo.ru/bachelor"],
    "mgu": ["https://cpk.msu.ru/", "https://msu.ru/entrance/pr-b-2025.php"],
}

# Документы, которые нужны всегда (испытания, минимальные баллы): скачиваются, даже если обход до них не дошёл
DOCS = {
    "mgu": ["https://cpk.msu.ru/files/2026/minimum.pdf", "https://cpk.msu.ru/files/2026/kcp_bak.pdf"],
}


# В базе МГУ может называться и mgu (data/universities.csv), и msu (фикстура): настройки одни
ALIASES = {"msu": "mgu"}


class Command(BaseCommand):
    help = "Собрать данные вуза с его сайта и загрузить в базу: vuz_scan + import_scan одной командой"

    def add_arguments(self, parser):
        parser.add_argument("university", help="slug вуза в базе (data/universities.csv), например mgu")
        parser.add_argument("--site", help="Сайт вуза, если в карточке вуза его нет или он другой")
        parser.add_argument("--start", action="append", default=[], help="Страница приёмной комиссии (можно несколько)")
        parser.add_argument("--limit", type=int, default=200, help="Сколько страниц обойти (по умолчанию 200)")
        parser.add_argument("--delay", type=float, default=3, help="Пауза между запросами, секунд (по умолчанию 3)")
        parser.add_argument("--no-scan", action="store_true", help="Не обходить сайт, загрузить последнюю собранную папку")
        parser.add_argument("--keep-exams", action="store_true",
                            help="Не стирать предметы ЕГЭ перед загрузкой (по умолчанию стираются и пишутся заново)")
        parser.add_argument("--dry-run", action="store_true", help="Показать, что изменится в базе, ничего не сохранять")

    def handle(self, *args, **options):
        university = University.objects.filter(slug=options["university"]).first()
        if university is None:
            raise CommandError(f"Вуза «{options['university']}» нет в базе. Список: data/universities.csv")
        site = options["site"] or university.website
        if not site:
            raise CommandError("У вуза в базе не указан сайт — передайте --site домен")
        domain = urlsplit(site if "://" in site else f"https://{site}").netloc.removeprefix("www.")
        key = ALIASES.get(university.slug, university.slug)
        start = options["start"] or START.get(key, [])

        if not options["no_scan"]:
            self.stdout.write(self.style.MIGRATE_HEADING(f"1. Обхожу сайт {domain}"
                                                         + (f" (начинаю с {', '.join(start)})" if start else "")))
            scan = ["vuz_scan", domain, "--limit", str(options["limit"]), "--delay", str(options["delay"])]
            for url in start:
                scan += ["--start", url]
            for url in DOCS.get(key, []):
                scan += ["--doc", url]
            call_command(*scan, stdout=self.stdout, stderr=self.stderr)

        folders = sorted(p for p in (Path("data/parsed") / domain).glob("*") if p.is_dir())
        if not folders:
            raise CommandError(f"Собранных данных нет: data/parsed/{domain}/ пуста. Сайт не открылся — см. ошибки выше")
        folder = folders[-1]
        if folder.name != date.today().isoformat() and not options["no_scan"]:
            self.stdout.write(self.style.WARNING(f"Сегодня ничего не скачалось — загружаю прошлый сбор {folder.name}"))

        self.stdout.write(self.style.MIGRATE_HEADING(f"\n2. Загружаю в базу: {folder}"))
        load = ["import_scan", str(folder), university.slug]
        if not options["keep_exams"]:
            load.append("--reset-exams")
        if options["dry_run"]:
            load.append("--dry-run")
        call_command(*load, stdout=self.stdout, stderr=self.stderr)
        self.stdout.write(self.style.SUCCESS(
            f"\nГотово. Проверьте в отчёте выше: сколько конкурсов, баллов и предметов записано. "
            f"Если баллов нет — закоммитьте data/parsed/{domain} и напишите, формат вуза надо дописать."))
