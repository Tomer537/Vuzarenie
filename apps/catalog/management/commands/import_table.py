"""Импорт таблицы программ: программы, факультеты, кафедры, предметы ЕГЭ и проходные баллы — одной строкой.

    python manage.py import_table data/tables/bmstu.csv              # загрузить
    python manage.py import_table data/tables/bmstu.csv --dry-run    # только проверить, ничего не сохранять

Формат и правила заполнения — docs/Таблицы-программ.md, пустой шаблон — data/tables/_шаблон.csv.
Одна строка = одна программа. Столбцы (порядок не важен, лишние — ошибка, чтобы опечатки не терялись):

    university      slug вуза из базы (bmstu) — вуз должен уже быть (import_csv data/universities.csv)
    faculty_short   сокращение факультета (ИУ)                       — пусто можно
    faculty         полное название факультета                       — пусто: программа без факультета
    department      кафедра «ИУ7 - Программное обеспечение…»         — пусто можно
    direction       код направления (09.03.04) — должен быть в базе
    name            название программы; пусто — название направления
    study_form      full / mixed / part (или очная / очно-заочная / заочная); пусто — очная
    duration_years  срок, лет
    tuition_fee     стоимость в год, ₽
    exams           предметы: «russian:40; math:39; physics:39 | informatics:44»
                    «;» — обязательные, «|» — один на выбор, «:число» — минимальный балл (можно без него)
    budget_2025     проходной балл на бюджет за 2025          (год — любой, столбцов сколько угодно)
    budget_places_2025  бюджетных мест в 2025
    paid_2025       проходной балл на платное за 2025
    paid_places_2025    платных мест в 2025 (необязательный столбец)
    url             страница программы
    scores_url      откуда баллы (обязателен, если в строке есть баллы; пусто — берём url)
    checked_at      дата проверки 2026-10-05 или 05.10.2026; пусто — сегодня
    description     описание своими словами

Как обновляется база:
  - вуз и направление только ищутся; факультет, если его нет, создаётся (по вузу и названию);
  - программа ищется по вузу + направлению + названию + кафедре. Нет программы с такой кафедрой,
    но есть та же программа без кафедры (из data/programs.csv) — кафедра дописывается ей, дубля нет;
  - поля программы берутся из строки как есть: пустая ячейка = поле пустое;
  - exams: пусто — предметы не трогаем, заполнено — заменяем список целиком;
  - баллы: пустая ячейка — запись за этот год не трогаем, заполнена — создаём или обновляем.
Сначала проверяется весь файл; есть хоть одна ошибка — не сохраняется ничего, выводятся все ошибки.
"""
import csv
import io
import re
from datetime import date, datetime
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max

from apps.catalog.models import Direction, Faculty, Program, University
from apps.scores.models import PassingScore, ProgramSubject, Subject

BASE_COLUMNS = {
    "university", "faculty_short", "faculty", "department", "direction", "name", "study_form",
    "duration_years", "tuition_fee", "exams", "url", "scores_url", "checked_at", "description",
}
REQUIRED_COLUMNS = {"university", "direction"}
SCORE_COLUMN = re.compile(r"^(budget|paid)(_places)?_(\d{4})$")  # budget_2025, budget_places_2025, paid_2025…

STUDY_FORMS = {
    "": Program.StudyForm.FULL_TIME,
    "full": Program.StudyForm.FULL_TIME, "очная": Program.StudyForm.FULL_TIME,
    "mixed": Program.StudyForm.MIXED, "очно-заочная": Program.StudyForm.MIXED,
    "part": Program.StudyForm.PART_TIME, "заочная": Program.StudyForm.PART_TIME,
}

# Как ещё могут написать предмет (кроме кода и названия из базы)
SUBJECT_ALIASES = {
    "русский": "russian", "русский язык": "russian",
    "математика": "math", "профильная математика": "math", "математика профильная": "math",
    "информатика и икт": "informatics", "икт": "informatics",
    "обществознание": "social", "общество": "social",
    "иностранный": "foreign", "иностранный язык": "foreign", "английский": "foreign", "английский язык": "foreign",
    "творческое": "creative", "профессиональное": "professional", "дви": "dvi",
}


class RowError(Exception):
    pass


class Command(BaseCommand):
    help = "Импорт таблицы программ (факультеты, кафедры, предметы, проходные баллы); --dry-run — только проверить"

    def add_arguments(self, parser):
        parser.add_argument("files", nargs="+", help="CSV-файлы таблиц")
        parser.add_argument("--dry-run", action="store_true", help="Проверить и показать итог, ничего не сохраняя")

    def handle(self, *args, **options):
        self.subjects = subject_lookup()
        for path in options["files"]:
            self.import_file(Path(path), options["dry_run"])

    # ---------- файл ----------

    def import_file(self, path, dry_run):
        if not path.exists():
            raise CommandError(f"Файл не найден: {path}")
        header, rows = read_table(path)

        unknown = [c for c in header if c not in BASE_COLUMNS and not SCORE_COLUMN.match(c)]
        missing = REQUIRED_COLUMNS - set(header)
        if unknown or missing:
            problems = []
            if missing:
                problems.append(f"нет столбцов: {', '.join(sorted(missing))}")
            if unknown:
                problems.append(f"непонятные столбцы: {', '.join(unknown)}")
            raise CommandError(f"{path}: " + "; ".join(problems))

        # 1. Проверка: каждую строку разбираем в «план», ничего не сохраняя
        plans, errors, seen = [], [], {}
        self.file_faculties = {}  # (id вуза, сокращение) → полное название из строк выше в этом файле
        for line, row in rows:
            try:
                plan = self.parse_row(row)
            except RowError as e:
                errors.append(f"строка {line}: {e}")
                continue
            plan["line"] = line
            key = (plan["university"].pk, plan["direction"].pk, plan["name"], plan["department"])
            if key in seen:
                errors.append(f"строка {line}: та же программа, что в строке {seen[key]}")
                continue
            seen[key] = line
            plans.append(plan)

        if errors:
            raise CommandError(f"{path}: ошибок {len(errors)}, ничего не сохранено\n" + "\n".join(errors))

        # 2. Запись: всё или ничего
        with transaction.atomic():
            stats = self.save_plans(plans)
            if dry_run:
                transaction.set_rollback(True)

        prefix = "ПРОВЕРКА (ничего не сохранено) " if dry_run else ""
        self.stdout.write(self.style.SUCCESS(
            f"{prefix}{path}: программ новых {stats['created']}, обновлено {stats['updated']}; "
            f"факультетов новых {stats['faculties']}; предметов {stats['subjects']}; баллов {stats['scores']}"
        ))

    # ---------- разбор строки ----------

    def parse_row(self, row):
        university = find_university(row.get("university", ""))
        code = row.get("direction", "")
        try:
            direction = Direction.objects.get(code=code)
        except Direction.DoesNotExist:
            raise RowError(f"направления «{code}» нет в базе (data/directions.csv)")

        form = row.get("study_form", "").lower()
        if form not in STUDY_FORMS:
            raise RowError(f"study_form «{form}»: нужно full / mixed / part (или очная / очно-заочная / заочная)")

        faculty_name, faculty_short = row.get("faculty", ""), row.get("faculty_short", "")
        if faculty_short and not faculty_name:
            # Только сокращение: полное название — из строки выше в этом файле или из базы
            faculty_name = self.file_faculties.get((university.pk, faculty_short))
            if not faculty_name:
                faculty = Faculty.objects.filter(university=university, short_name=faculty_short).first()
                if faculty is None:
                    raise RowError(f"факультета «{faculty_short}» ещё нет — заполните и столбец faculty (полное название)")
                faculty_name = faculty.name
        elif faculty_short:
            self.file_faculties[(university.pk, faculty_short)] = faculty_name

        checked_at = parse_date(row.get("checked_at", "")) or date.today()
        url = row.get("url", "")
        scores = parse_scores(row)
        scores_url = row.get("scores_url", "") or url
        if scores and not scores_url:
            raise RowError("есть баллы, но нет источника: заполните scores_url (или url)")
        for value in (url, scores_url):
            if value and not value.startswith(("http://", "https://")):
                raise RowError(f"ссылка должна начинаться с https://: «{value}»")

        return {
            "university": university,
            "direction": direction,
            "faculty_name": faculty_name,
            "faculty_short": faculty_short,
            "department": normalize_department(row.get("department", "")),
            "name": row.get("name", "") or direction.name,  # пусто — как направление (Program.save)
            "study_form": STUDY_FORMS[form],
            "duration_years": parse_int(row, "duration_years"),
            "tuition_fee": parse_int(row, "tuition_fee"),
            "exams": parse_exams(row.get("exams", ""), self.subjects),
            "scores": scores,
            "url": url,
            "scores_url": scores_url,
            "checked_at": checked_at,
            "description": row.get("description", ""),
        }

    # ---------- запись ----------

    def save_plans(self, plans):
        stats = {"created": 0, "updated": 0, "faculties": 0, "subjects": 0, "scores": 0}
        for plan in plans:
            faculty = self.get_faculty(plan, stats)
            program, is_new = find_program(plan)
            program.faculty = faculty
            program.department = plan["department"]
            program.name = plan["name"]
            for field in ("study_form", "duration_years", "tuition_fee", "url", "checked_at", "description"):
                setattr(program, field, plan[field])
            try:
                program.full_clean(validate_unique=False, validate_constraints=False)
            except ValidationError as e:
                raise CommandError(f"строка {plan['line']}: {'; '.join(e.messages)} — ничего не сохранено")
            program.save()
            stats["created" if is_new else "updated"] += 1

            if plan["exams"]:  # заполнено — заменяем список целиком
                program.subjects.all().delete()
                for subject, min_score, group in plan["exams"]:
                    ProgramSubject.objects.create(
                        program=program, subject=subject, min_score=min_score, choice_group=group,
                    )
                    stats["subjects"] += 1

            for (place_type, year), values in plan["scores"].items():
                PassingScore.objects.update_or_create(
                    program=program, year=year, place_type=place_type,
                    defaults={**values, "source_url": plan["scores_url"], "checked_at": plan["checked_at"]},
                )
                stats["scores"] += 1
        return stats

    def get_faculty(self, plan, stats):
        if not plan["faculty_name"]:
            return None
        university = plan["university"]
        faculty = Faculty.objects.filter(university=university, name=plan["faculty_name"]).first()
        if faculty is None:
            # Новый факультет — в конец списка вуза: порядок как в таблице
            last = Faculty.objects.filter(university=university).aggregate(m=Max("position"))["m"] or 0
            faculty = Faculty.objects.create(
                university=university, name=plan["faculty_name"],
                short_name=plan["faculty_short"], position=last + 1,
            )
            stats["faculties"] += 1
        elif plan["faculty_short"] and faculty.short_name != plan["faculty_short"]:
            faculty.short_name = plan["faculty_short"]
            faculty.save(update_fields=["short_name"])
        return faculty


# ---------- помощники ----------

def read_table(path):
    """→ (заголовок, [(номер строки, {столбец: значение без пробелов по краям})]).
    Разделитель «,» или «;» (русский Excel сохраняет CSV с «;»). Пустые строки пропускаются."""
    text = path.read_text(encoding="utf-8-sig")  # -sig: переживёт BOM из Excel
    first_line = text.split("\n", 1)[0]
    delimiter = ";" if first_line.count(";") > first_line.count(",") else ","
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter)  # переносы внутри кавычек — ок
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        raise CommandError(f"{path}: пустой файл")
    rows = []
    for cells in reader:
        line = reader.line_num  # номер строки в файле (последней, если в ячейке был перенос)
        if not any(c.strip() for c in cells):
            continue
        if len(cells) > len(header):
            raise CommandError(f"{path}: строка {line}: ячеек больше, чем столбцов (запятая без кавычек?)")
        rows.append((line, {h: (cells[i].strip() if i < len(cells) else "") for i, h in enumerate(header)}))
    return header, rows


def find_university(value):
    """По slug (bmstu), а если не нашлось — по сокращению или полному названию."""
    if not value:
        raise RowError("не заполнен university")
    university = University.objects.filter(slug=value).first()
    if university:
        return university
    found = list(University.objects.filter(short_name=value)) or list(University.objects.filter(name=value))
    if len(found) == 1:
        return found[0]
    raise RowError(f"вуза «{value}» нет в базе — нужен slug (как в data/universities.csv)")


def find_program(plan):
    """Программа по вузу + направлению + названию + кафедре. Если с этой кафедрой нет, но есть
    такая же без кафедры (из programs.csv) — берём её и допишем кафедру. → (программа, новая ли)."""
    same = Program.objects.filter(university=plan["university"], direction=plan["direction"], name=plan["name"])
    program = same.filter(department=plan["department"]).first()
    if program is None and plan["department"]:
        program = same.filter(department="").first()
    if program is not None:
        return program, False
    return Program(university=plan["university"], direction=plan["direction"]), True


def normalize_department(value):
    """«ИУ7—Программное…», «ИУ7 – …» → «ИУ7 - …»: в базе разделитель — дефис с пробелами."""
    parts = re.split(r"\s*[–—]\s*|\s+-\s+", value, maxsplit=1)
    return f"{parts[0].strip()} - {parts[1].strip()}" if len(parts) == 2 else value


def parse_int(row, column):
    value = re.sub(r"[\s ₽]", "", row.get(column, ""))
    if not value:
        return None
    if not value.isdigit():
        raise RowError(f"{column}: «{row[column]}» — нужно целое число без букв")
    return int(value)


def parse_date(value):
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    raise RowError(f"checked_at: «{value}» — нужна дата 2026-10-05 или 05.10.2026")


def parse_scores(row):
    """→ {("budget", 2025): {"score": 251, "places": 30}, ...} только по заполненным ячейкам."""
    result = {}
    for column in row:
        match = SCORE_COLUMN.match(column)
        if not match:
            continue
        place_type, is_places, year = match.group(1), bool(match.group(2)), int(match.group(3))
        value = parse_int(row, column)
        if value is None:
            continue
        if not is_places and not 0 < value <= 500:
            raise RowError(f"{column}: {value} — проходной балл должен быть от 1 до 500")
        entry = result.setdefault((place_type, year), {})
        entry["places" if is_places else "score"] = value
    return result


def subject_lookup():
    """{код, название, название без скобок, синоним (всё в нижнем регистре): Subject}."""
    lookup = {}
    for subject in Subject.objects.all():
        lookup[subject.code.lower()] = subject
        lookup[subject.name.lower()] = subject
        lookup[re.sub(r"\s*\(.*\)", "", subject.name).lower()] = subject
    by_code = {s.code: s for s in lookup.values()}
    for alias, code in SUBJECT_ALIASES.items():
        if code in by_code:
            lookup.setdefault(alias, by_code[code])
    return lookup


def parse_exams(text, subjects):
    """«russian:40; math:39; physics:39 | informatics:44» → [(Subject, мин. балл, группа выбора)].
    «;» разделяет предметы, «|» или «или» — варианты на выбор (у них общий номер группы)."""
    if not text:
        return []
    if not subjects:
        raise RowError("в базе нет предметов — сначала: python manage.py loaddata subjects")
    result, group, used = [], 0, set()
    for part in filter(None, (p.strip() for p in text.split(";"))):
        options = [o.strip() for o in re.split(r"\s*\|\s*|\s+или\s+", part) if o.strip()]
        if len(options) > 1:
            group += 1
        for option in options:
            match = re.fullmatch(r"(.+?)\s*[:\s]\s*(\d+)", option)
            name, min_score = (match.group(1), int(match.group(2))) if match else (option, None)
            subject = subjects.get(name.strip().lower())
            if subject is None:
                raise RowError(f"exams: предмет «{name}» не знаю — коды: {', '.join(sorted(_codes(subjects)))}")
            if subject.pk in used:
                raise RowError(f"exams: предмет «{name}» указан дважды")
            if min_score is not None and not 0 < min_score <= 100:
                raise RowError(f"exams: «{option}» — минимальный балл от 1 до 100")
            used.add(subject.pk)
            result.append((subject, min_score, group if len(options) > 1 else None))
    return result


def _codes(subjects):
    return {s.code for s in subjects.values()}
