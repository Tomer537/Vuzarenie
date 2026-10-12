"""Проходные баллы и программы Бауманки с сайта вуза — в базу. Без ИИ: только то, что написано на страницах.

    python manage.py parse_bmstu --dry-run       # скачать и показать, что изменится (ничего не сохранять)
    python manage.py parse_bmstu                 # скачать и сохранить
    python manage.py parse_bmstu --points баллы.html --education образование.html   # сохранённые страницы

Страницы (сохраняются в Safari: «Файл» → «Сохранить как» → «Исходный код страницы»):
  баллы        https://bmstu.ru/bachelor/previous_points  — конкурсы и баллы за 4 года
  образование  https://bmstu.ru/sveden/education/         — программы (профили) внутри конкурсов

Что делает:
  - конкурс = строка страницы баллов: направление + кафедра (или факультет: «27.03.05 ИБМ»).
    Ищет его в базе по коду направления и коду кафедры; нет — создаёт;
  - баллы: проходной на бюджет и платное, средний балл зачисленных, знаки вместо балла
    (все места заняли льготники, заняты не все места, мест не было). Ячейку «н/д» не трогает;
  - программы из «Образования» раскладывает по конкурсам, с пометками: пилотный проект,
    отраслевая, адаптационный план. Программ, которых больше нет на сайте, в базе не остаётся;
  - печатает, что в базе не совпало с сайтом: старые цифры, конкурсы, которых на сайте нет.
    Такие конкурсы НЕ удаляет — решает человек.
"""
import re
from datetime import date
from urllib.parse import quote

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import Direction, Faculty, Program, Track, University
from apps.scores.models import PassingScore
from apps.sources import bmstu, sveden

SLUG = "bmstu"


class Command(BaseCommand):
    help = "Баллы и программы МГТУ им. Баумана с bmstu.ru → база (--dry-run — только показать)"

    def add_arguments(self, parser):
        parser.add_argument("--points", help="Сохранённая страница проходных баллов вместо скачивания")
        parser.add_argument("--education", help="Сохранённая страница /sveden/education/ вместо скачивания")
        parser.add_argument("--no-education", action="store_true", help="Только баллы, программы не трогать")
        parser.add_argument("--dry-run", action="store_true", help="Показать, что изменится, ничего не сохранять")
        parser.add_argument("--as-browser", action="store_true", help="Представиться браузером, если сайт не пускает бота")

    def handle(self, *args, **options):
        university = University.objects.filter(slug=SLUG).first()
        if university is None:
            raise CommandError(f"Вуза «{SLUG}» нет в базе: python manage.py import_csv data/universities.csv …")

        try:
            points = bmstu.parse_points(self.load(options["points"], bmstu.POINTS_URL, options["as_browser"]))
        except bmstu.PageError as e:
            raise CommandError(f"Страница баллов не разобрана: {e}")
        rows = None
        if not options["no_education"]:
            html = self.load(options["education"], bmstu.EDUCATION_URL, options["as_browser"])
            rows = bmstu.tracks(sveden.education_programs(html))
            if not rows:
                raise CommandError("На странице «Образование» не нашлось ни одной программы бакалавриата и специалитета")

        with transaction.atomic():
            report = Sync(university).run(points, rows)
            if options["dry_run"]:
                transaction.set_rollback(True)
        self.print_report(points, report, options["dry_run"])

    def load(self, path, url, as_browser):
        if path:
            try:
                with open(path, "rb") as f:
                    return f.read()
            except OSError as e:
                raise CommandError(f"Не открылся файл {path}: {e}")
        from apps.news.services import FetchError, fetch  # вежливо: пауза, таймаут, свой User-Agent
        try:
            return fetch(url, as_browser=as_browser)
        except FetchError as e:
            raise CommandError(f"Не скачалось {url}: {e}. Сохраните страницу в браузере и передайте файлом")

    def print_report(self, points, r, dry_run):
        out, style = self.stdout.write, self.style
        years = points["years"]
        out(f"Сайт: конкурсов {len(points['competitions'])}, годы {years[-1]}–{years[0]}.")
        out(f"Конкурсы: нашлось в базе {r['matched']}, новых {len(r['created'])}. "
            f"Баллов записано {r['scores']}.")
        if r["tracks"] is not None:
            out(f"Программы: записано {r['tracks']}, удалено старых {r['tracks_deleted']}.")
        sections = [
            ("Новые конкурсы (не было в базе)", r["created"], style.SUCCESS),
            ("В базе другой балл, записан как на сайте", r["changed"], style.WARNING),
            ("Конкурсу в базе дописана кафедра", r["department_added"], style.SUCCESS),
            ("На сайте нет данных, а в базе есть балл — оставлен как был", r["kept"], style.WARNING),
            ("Конкурсы в базе, которых нет на странице баллов — проверьте и удалите сами, если лишние",
             r["not_on_site"], style.WARNING),
            ("Программы без конкурса на странице баллов — не записаны", r["tracks_unmatched"], style.WARNING),
            ("Конкурса нет в справочнике направлений — пропущен", r["no_direction"], style.ERROR),
            ("Несколько конкурсов в базе подходят под одну строку сайта — взят первый", r["ambiguous"], style.ERROR),
            ("Знаки не из легенды — значения нет", points["warnings"], style.WARNING),
        ]
        for title, items, item_style in sections:
            if items:
                out(item_style(f"\n{title} ({len(items)}):"))
                for item in items:
                    out(f"  {item}")
        if dry_run:
            out(style.WARNING("\nПРОВЕРКА: ничего не сохранено. Запустите без --dry-run, чтобы записать."))
        else:
            out(style.SUCCESS("\nСохранено."))


class Sync:
    """Записывает разобранные страницы в базу и собирает отчёт. Вызывать внутри транзакции."""

    def __init__(self, university):
        self.university = university
        self.today = date.today()
        self.index = {}  # (код направления, код кафедры) → [конкурсы в базе]
        for program in Program.objects.filter(university=university).select_related("direction", "faculty"):
            self.index.setdefault((program.direction.code, program.department_code), []).append(program)

    def run(self, points, track_rows):
        r = {
            "matched": 0, "created": [], "changed": [], "scores": 0, "not_on_site": [], "no_direction": [],
            "ambiguous": [], "kept": [], "department_added": [], "tracks": None, "tracks_deleted": 0, "tracks_unmatched": [],
        }
        competitions = {}  # (направление, кафедра или факультет) → конкурс
        for c in points["competitions"]:
            program = self.competition(c, r)
            if program is not None:
                competitions[(c["direction"], c["department"])] = program
                self.save_scores(program, c, r)

        on_site = {p.pk for p in competitions.values()}
        for programs in self.index.values():
            for p in programs:
                if p.pk not in on_site:
                    r["not_on_site"].append(f"{p.direction.code} {p.department or p.name}")

        if track_rows is not None:
            self.save_tracks(track_rows, competitions, r)
        return r

    def competition(self, c, r):
        where = f"{c['direction']} {c['department']}"
        found = self.index.get((c["direction"], c["department"]), [])
        if not found:
            # Конкурс в базе без кафедры (заводили руками) и он единственный у направления — это он; допишем кафедру
            same = [p for (code, _), ps in self.index.items() if code == c["direction"] for p in ps]
            if len(same) == 1 and not same[0].department:
                found = same
                same[0].department = c["department"]
                same[0].save(update_fields=["department"])
                r["department_added"].append(f"{where} {same[0].name}")
        if len(found) > 1:
            r["ambiguous"].append(f"{where}: {', '.join(p.name for p in found)}")
        if found:
            r["matched"] += 1
            return found[0]

        direction = Direction.objects.filter(code=c["direction"]).first()
        if direction is None:
            r["no_direction"].append(f"{where} {c['direction_name']}")
            return None
        # Полное название кафедры («ИУ7 - Программное обеспечение…») — у другого конкурса этой же кафедры
        sibling = next(
            (p for programs in self.index.values() for p in programs if p.department_code == c["department"]),
            None,
        )
        letters = re.match(r"[^\d\s]+", c["department"])  # «СМ10 г. Мытищи» → «СМ», «ИБМ» → «ИБМ»
        faculty = sibling.faculty if sibling else Faculty.objects.filter(
            university=self.university, short_name=letters.group(0) if letters else "",
        ).first()
        program = Program.objects.create(
            university=self.university, direction=direction, faculty=faculty,
            department=sibling.department if sibling else c["department"], checked_at=self.today,
        )
        self.index.setdefault((c["direction"], c["department"]), []).append(program)
        r["created"].append(f"{where} {c['direction_name']}")
        return program

    def save_scores(self, program, c, r):
        where = f"{c['direction']} {c['department']}"
        existing = {(s.year, s.place_type): s for s in program.scores.all()}
        for year, s in c["scores"].items():
            entries = [
                (PassingScore.PlaceType.BUDGET, s["budget"], s["budget_mark"], s["avg"]),
                (PassingScore.PlaceType.PAID, s["paid"], s["paid_mark"], None),
            ]
            for place_type, score, mark, avg in entries:
                old = existing.get((year, place_type))
                if score is None and not mark and avg is None:
                    if old is not None and old.score is not None:  # «н/д» на сайте: в базе ничего не трогаем
                        r["kept"].append(f"{where}, {year}, {old.get_place_type_display().lower()}: {old.score}")
                    continue
                if old is not None and old.score is not None and old.score != score:
                    new = score if score is not None else PassingScore.Mark(mark).label.lower()
                    r["changed"].append(f"{where}, {year}, {old.get_place_type_display().lower()}: было {old.score}, стало {new}")
                defaults = {
                    "score": score, "mark": mark, "source_url": bmstu.POINTS_URL, "checked_at": self.today,
                }
                if place_type == PassingScore.PlaceType.BUDGET:
                    defaults["avg_score"] = avg
                PassingScore.objects.update_or_create(
                    program=program, year=year, place_type=place_type, defaults=defaults,
                )
                r["scores"] += 1

    def save_tracks(self, rows, competitions, r):
        kept = set()
        for t in rows:
            program = (
                competitions.get((t["direction"], t["department"]))
                or competitions.get((t["direction"], t["faculty"]))  # конкурс на весь факультет: ИБМ3 → «ИБМ»
            )
            if program is None:
                r["tracks_unmatched"].append(f"{t['code']} {t['department']} {t['name']} ({t['section']})")
                continue
            track = Track.objects.filter(program__university=self.university, code=t["code"]).first() or Track(code=t["code"])
            track.program = program
            track.name = t["name"]
            track.department = t["department"]
            track.duration = t["duration"]
            track.is_pilot, track.is_industry, track.is_adapted = t["is_pilot"], t["is_industry"], t["is_adapted"]
            track.plan_url = quote(t["plan_url"], safe=":/?&=%#") if t["plan_url"] else ""
            track.source_url = bmstu.EDUCATION_URL
            track.checked_at = self.today
            track.save()
            kept.add(track.pk)
        r["tracks"] = len(kept)
        deleted, _ = Track.objects.filter(program__university=self.university).exclude(pk__in=kept).delete()
        r["tracks_deleted"] = deleted
