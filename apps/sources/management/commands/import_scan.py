"""Папка, которую собрал vuz_scan, → база сайта. Без ИИ: переносится только то, что лежит в CSV.

    python manage.py import_scan data/parsed/bmstu.ru/2026-10-13 bmstu --dry-run   # показать, что изменится
    python manage.py import_scan data/parsed/bmstu.ru/2026-10-13 bmstu             # записать

Что куда:
  programs.csv   → программы обучения внутри конкурсов (бакалавриат и специалитет). Конкурс ищется по коду
                   направления и кафедре; кафедры нет — по названию или единственному конкурсу направления
  admission.csv  → результаты приёма по направлению: зачислено на бюджет и платное, средний балл.
                   Года в этой таблице у вузов нет: берётся последняя приёмная кампания на дату сбора
                   (собрано в октябре 2026 → 2026), это видно в поле «Откуда год». Свой год — --admission-year
  таблицы страниц → проходные и средние баллы, места, цены. Год — из шапки или заголовка таблицы;
                   нет нигде — таблица не загружается, пока не указан --year
  PDF результатов приёма по программам (СПбГУ: priem_bac_spec_2025.pdf) → конкурсы последнего года и баллы
                   за все годы: проходной (с индивидуальными достижениями), средний, бюджет и платное.
                   Год — из заголовка PDF. Старые годы только дописывают историю программ последнего года
  PDF «Информация о результатах приёма за 2025 год» из /sveden/ → результаты приёма, год из заголовка
  PDF перечня испытаний по программам → предметы ЕГЭ конкретной программы
  features.csv   → особенности конкурсов (есть коды направлений) или вуза целиком (кодов нет) — «На проверке»
  partners.csv   → партнёрские программы — «На проверке»: упоминание компании ещё не значит, что есть программа

Конкурсы, которых нет в базе, создаёт сам (--no-create — не создавать): по строкам страницы баллов
(только самого свежего года таблицы — исторические строки конкурс не создают) и по программам из /sveden/.
Направление, которого нет в справочнике, тоже создаётся — с названием с сайта вуза.
Удаляет только устаревшие программы обучения вуза (их нет в новом programs.csv) и, если есть PDF результатов
приёма, конкурсы без кафедры, которых нет в приёме последнего года и в которые человек ничего не вносил
(это старые программы из /sveden/: там перечислены и те, где набора уже нет). --keep-old — не удалять.
Всё, что не совпало, печатает.
Решения человека в админке («Подтверждено», «Не подтвердилось») повторная загрузка не трогает.
"""
import csv
import hashlib
import json
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.parse import quote

from django.core.management.base import BaseCommand, CommandError
from django.db import models, transaction

from apps.catalog.models import Direction, Faculty, Program, Track, University
from apps.scores.models import AdmissionResult, PassingScore, ProgramSubject, Subject
from apps.sources import exams, features, groups, jsonscores, kcptables, nametables, pdfresults, scoretables, sveden, tables
from apps.sources.models import Feature, Partner, Partnership, ProgramFeature, UniversityFeature

PENDING = ProgramFeature.Status.PENDING
NOT_PARTNERS = {"базовая кафедра"}  # находка-подсказка, а не компания


STUDY_FORMS = {"очная": Program.StudyForm.FULL_TIME, "очно-заочная": Program.StudyForm.MIXED,
               "заочная": Program.StudyForm.PART_TIME}
# «(с дополнительной квалификацией «Программист»)» — СПбГУ дописал к старым названиям программ
EXTRA_QUALIFICATION = re.compile(r"\(\s*с\s+дополнительн\w*\s+квалификаци.*$", re.IGNORECASE)


def read_csv(path):
    if not path.exists():
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


FACULTY_SUFFIX = re.compile(r"^(.*\S)\s*\(([А-ЯЁA-Z][А-ЯЁA-Z -]{1,20})\)\s*$")


def split_faculty(name):
    """«Computer Science/Информатика (ФПМИ)» → ("Computer Science/Информатика", "ФПМИ"): МФТИ пишет
    физтех-школу в скобках в названии программы. Скобки не из заглавных букв не трогаем."""
    match = FACULTY_SUFFIX.match(name or "")
    return (match.group(1), match.group(2).strip()) if match else (name or "", "")


def normalize(name):
    return re.sub(r"\s+", " ", (name or "").strip().lower().replace("ё", "е"))


def group_subjects(rows):
    """[(«Математика, физика/информатика, русский язык», None)] или [(«математика», 75), («физика/информатика», 70)]
    → [(код, мин. балл, группа выбора)]. Предметы через «/» в одной строке — один на выбор."""
    subjects, choice = [], 0
    for text, min_score in rows:
        found = exams.parse_cell(text)
        local = {}
        for code, score, group in found:
            if group:
                group = local.setdefault(group, choice + len(local) + 1)
            subjects.append((code, score if score is not None else min_score, group))
        choice += len(local)
    return exams._unique(subjects)


def faculty_key(row):
    """МГУ: программы с одним названием на разных факультетах — разные конкурсы."""
    return groups.key(row["faculty"]) if row.get("by_faculty") else ""


def program_key(name):
    """Название программы для сравнения: «Биофизика и биоинформатика (ФБМФ)» и «… (БИТ)» — без школы в скобках."""
    return groups.key(split_faculty(name)[0])


def track_code(row):
    """Код программы у вуза; нет своего (только код направления) — направление + метка названия,
    чтобы программы одного направления не затирали друг друга."""
    if row["code"] and row["code"] != row["direction"]:
        return row["code"][:40]
    return f"{row['direction']}-{hashlib.md5(normalize(row['name']).encode()).hexdigest()[:6]}"


def to_int(text):
    text = re.sub(r"\s", "", text or "")
    return int(text) if text.isdigit() else None


def to_decimal(text):
    try:
        return Decimal(text).quantize(Decimal("0.01")) if text else None
    except InvalidOperation:
        return None


class Command(BaseCommand):
    help = "Папка vuz_scan → база: программы, результаты приёма, баллы, цены, особенности, партнёры"

    def add_arguments(self, parser):
        parser.add_argument("folder", help="Папка с результатом vuz_scan: data/parsed/<домен>/<дата>")
        parser.add_argument("university", help="slug вуза в базе, например bmstu")
        parser.add_argument("--year", type=int, help="Год для таблиц баллов, где его нет ни в шапке, ни в заголовке")
        parser.add_argument("--admission-year", type=int,
                            help="Год результатов приёма из /sveden/ (по умолчанию — последняя кампания на дату сбора)")
        parser.add_argument("--no-create", action="store_true",
                            help="Не создавать конкурсы и направления, которых нет в базе — только обновлять")
        parser.add_argument("--keep-old", action="store_true",
                            help="Не удалять конкурсы без кафедры, которых нет в приёме последнего года (см. ниже)")
        parser.add_argument("--reset-exams", action="store_true",
                            help="Сначала стереть предметы ЕГЭ у всех конкурсов вуза (если прошлая загрузка записала лишнее)")
        parser.add_argument("--dry-run", action="store_true", help="Показать, что изменится, ничего не сохранять")

    def handle(self, *args, **options):
        self.folder = Path(options["folder"])
        if not (self.folder / "pages.csv").exists() and not (self.folder / "programs.csv").exists():
            raise CommandError(f"{self.folder}: это не папка vuz_scan (нет pages.csv и programs.csv)")
        self.university = University.objects.filter(slug=options["university"]).first()
        if self.university is None:
            raise CommandError(f"Вуза «{options['university']}» нет в базе. Сначала загрузите вузы: "
                               f"python manage.py import_csv data/universities.csv data/directions.csv")
        self.options = options
        self.create = not options["no_create"]
        try:  # дата сбора — из имени папки
            self.scanned = date.fromisoformat(self.folder.name)
        except ValueError:
            self.scanned = date.today()
        sources = self.folder / "sources.json"
        self.sources = json.loads(sources.read_text(encoding="utf-8")) if sources.exists() else {}
        self.report = {}

        with transaction.atomic():
            self.load_index()
            self.import_groups()       # конкурсные группы (МФТИ): конкурсы, баллы, программы внутри групп
            self.import_pdf_results()  # PDF «результаты приёма» по программам: конкурсы свежего года и баллы
            self.import_tables()   # сначала конкурсы со страницы баллов: там кафедра указана точно
            self.import_tracks()   # потом программы из /sveden/ садятся в эти конкурсы
            self.import_admission()
            self.import_exams()    # предметы — когда конкурсы уже есть
            self.import_features()
            self.import_partners()
            if options["dry_run"]:
                transaction.set_rollback(True)
        self.print_report()

    # ---------- общее ----------

    def note(self, section, line=None):
        items = self.report.setdefault(section, [])
        if line is not None:
            items.append(line)

    def count(self, section, n=1):
        self.report[section] = self.report.get(section, 0) + n

    def source_url(self, value, fallback_path=""):
        """У каждого факта — ссылка. Страница была сохранена из браузера (file:…) — ссылка на раздел сайта вуза."""
        if value.startswith(("http://", "https://")):
            return value
        if fallback_path and self.university.website:
            return self.university.website.rstrip("/") + fallback_path
        return ""

    def load_index(self):
        self.created = set()  # конкурсы, созданные этим запуском
        self.current = None   # конкурсы из приёма последнего года (PDF результатов, конкурсные группы); None — нет
        self.group_files, self.group_of, self.group_exams = set(), {}, []
        self.groups_found = False
        self.documents = self.load_documents()
        self.direction_names = {}
        for code, name in Direction.objects.values_list("code", "name"):
            self.direction_names.setdefault(code, set()).add(name)
        for row in read_csv(self.folder / "programs.csv"):
            if row.get("direction_name"):
                self.direction_names.setdefault(row["direction"], set()).add(row["direction_name"])
        self.programs = list(Program.objects.filter(university=self.university).select_related("direction", "faculty"))
        self.by_key, self.by_direction = {}, {}
        for p in self.programs:
            self.by_key.setdefault((p.direction.code, p.department_code), []).append(p)
            self.by_direction.setdefault(p.direction.code, []).append(p)

    def find(self, direction, department="", name="", faculty_wide=False):
        """Конкурсы для строки: по кафедре; по названию; единственный конкурс направления.
        faculty_wide — ещё и конкурс на весь факультет («ИБМ3» → «ИБМ»): годится для программ обучения,
        но не для баллов — балл кафедры не равен баллу общего конкурса факультета.
        → список (пустой — не нашли или непонятно какой)."""
        if department:
            found = self.by_key.get((direction, department))
            if found:
                return found
            plain = re.fullmatch(r"([^\d\s]+)\d+", department)  # «ИБМ3», но не «ИБМ3К» (филиал)
            if faculty_wide and plain:
                return self.by_key.get((direction, plain.group(1)), [])
            return []
        candidates = self.by_direction.get(direction, [])
        if name:
            same = [p for p in candidates if p.name.strip().lower() == name.strip().lower()]
            if same:
                return same
        return candidates if len(candidates) == 1 else []

    def direction(self, code, name=""):
        """Направление из справочника; нет — создаём с названием с сайта вуза (если оно есть)."""
        direction = Direction.objects.filter(code=code).first()
        if direction is None and self.create and name:
            direction = Direction.objects.create(code=code, name=name[:255])
            self.note("Направления не было в справочнике — добавлено с названием с сайта вуза", f"{code} {name}")
        return direction

    def find_without_department(self, direction, name):
        """Вуз без кафедр (МФТИ): каждая программа направления — свой конкурс, ищем по названию.
        Общий конкурс направления из старой таблицы (название = названию направления) — если он один.
        Есть PDF результатов приёма (СПбГУ) — только среди конкурсов последнего года."""
        candidates = self.by_direction.get(direction, [])
        if self.current is not None:
            candidates = [p for p in candidates if p.pk in self.current]
        clean, _ = split_faculty(name)
        wanted = {normalize(name), normalize(clean)}
        # Конкурс из прошлого запуска мог сохраниться с кодом или «(ФПМИ)» в названии — сравниваем без них
        same = [p for p in candidates
                if {normalize(p.name), normalize(split_faculty(sveden.split_own_code(p.name)[1])[0])} & wanted]
        if same:
            return same
        generic = [p for p in candidates if p.pk not in self.created and p.name_differs is False]
        return generic if len(candidates) == 1 and len(generic) == 1 else []

    def find_group(self, t):
        """Конкурсная группа для программы из /sveden/: по таблице «программа → группа» (испытания, места);
        нет там — единственная группа этой школы на направлении; или группа с тем же названием."""
        direction, (name, short) = t["direction"], split_faculty(t["name"])
        program = self.group_of.get((direction, program_key(t["name"])))
        if program:
            return [program]
        current = [p for p in self.by_direction.get(direction, []) if p.pk in self.current]
        same_name = [p for p in current if groups.key(p.name) == program_key(t["name"])]
        if same_name:
            return same_name[:1]
        same_school = [p for p in current if short and p.faculty and short in (p.faculty.short_name, p.faculty.name)]
        if len(same_school) == 1:
            return same_school
        if len(current) == 1:  # ИТМО: конкурс — направление целиком, программы внутри
            return current
        self.note("Программы из /sveden/ без конкурсной группы — не записаны", f"{direction} {t['name'][:80]}")
        return []

    def faculty(self, short, full_name=""):
        """Факультет по сокращению. Нет — создаём; полное название — если оно есть на сайте
        («Физтех-школа радиотехники и компьютерных технологий»), иначе только сокращение.
        Факультет, у которого было одно сокращение, получает полное название."""
        if not short:
            return None
        faculties = Faculty.objects.filter(university=self.university)
        found = faculties.filter(models.Q(short_name=short) | models.Q(name=short)).first()
        if found is None and self.create:
            found = Faculty.objects.create(university=self.university, name=full_name or short,
                                           short_name=short if full_name else "")
            self.note("Создан факультет" + ("" if full_name else
                      " (только сокращение — полное название можно дописать в админке)"), full_name or short)
        elif found is not None and full_name and found.name == short and not faculties.filter(name=full_name).exists():
            found.name, found.short_name = full_name, short
            found.save(update_fields=["name", "short_name"])
            self.note("Факультету дописано полное название", f"{short} — {full_name}")
        return found

    def tidy_program(self, program, track_name):
        """Конкурс из прошлого запуска с «(ФПМИ)» или «(СВ.5011.*)» в названии — убрать, проставить факультет."""
        clean, short = split_faculty(sveden.split_own_code(program.name)[1])
        if not short:
            short = split_faculty(track_name)[1]
        changed = []
        if clean != program.name:
            program.name = clean
            changed.append("name")
        if short and program.faculty_id is None:
            program.faculty = self.faculty(short)
            changed.append("faculty")
        if changed:
            program.save(update_fields=changed)

    def create_program(self, direction_code, department, name="", direction_name="", form=""):
        direction = self.direction(direction_code, direction_name)
        if direction is None:
            return None
        name, short = split_faculty(name)
        letters = re.match(r"[^\d\s]+", department or "")
        faculty = self.faculty(short or (letters.group(0) if department and letters else ""))
        program = Program.objects.create(
            university=self.university, direction=direction, faculty=faculty,
            department=department, name=name[:255], checked_at=self.scanned,
            study_form=STUDY_FORMS.get(form, Program.StudyForm.FULL_TIME),
        )
        self.programs.append(program)
        self.created.add(program.pk)
        self.by_key.setdefault((direction_code, program.department_code), []).append(program)
        self.by_direction.setdefault(direction_code, []).append(program)
        self.note("Создан конкурс", f"{direction_code} {department or program.name}")
        return program

    # ---------- конкурсные группы (МФТИ) → конкурсы, баллы, программы внутри групп ----------

    def table_rows(self, t):
        with open(self.folder / t["file"], encoding="utf-8-sig", newline="") as f:
            return list(csv.reader(f))

    def table_title(self, t, rows):
        """Заголовок таблицы из tables.csv; пустой (старый vuz_scan не видел заголовок за пустыми <b> страниц
        из Word) — ищем ту же таблицу на сохранённой странице ещё раз."""
        if t["title"] and scoretables.YEAR.search(t["title"]):
            return t["title"]
        page = self.folder / (t["file"].split("_table")[0] + ".html")
        if page.exists():
            for table in tables.find_tables(page.read_bytes()):
                if table["rows"] == rows:
                    return table["title"]
        return t["title"]

    def name_tables(self):
        """Таблицы баллов без кодов направлений (МГУ) → таблицы как у import_groups. Код направления —
        из других таблиц вуза, где программа стоит рядом с кодом, или из справочника по названию."""
        available = [(t, self.table_rows(t)) for t in read_csv(self.folder / "tables.csv")
                     if (self.folder / t["file"]).exists()]
        index = nametables.code_index([(t["title"], rows) for t, rows in available])
        names = dict(Direction.objects.values_list("code", "name"))
        result = []
        for t, rows in available:
            table = nametables.score_table(rows, self.table_title(t, rows), t["source"])
            if table is None or not table["rows"] or not self.source_url(t["source"]):
                continue
            self.group_files.add(t["file"])
            converted = []
            for r in table["rows"]:
                name, form = r["name"], "очная"
                part_time = re.search(r"\s*\(\s*(очно-заочн|заочн)\w*\s*\)", name, re.IGNORECASE)
                if part_time:
                    name, form = name.replace(part_time.group(0), "").strip(), (
                        "очно-заочная" if part_time.group(1).lower().startswith("очно") else "заочная")
                code = nametables.find_code(r["faculty"], name, index, names, form)
                if code is None:
                    self.note("Баллы без кода направления: не нашёл направление — не записаны",
                              f"{table['year']}: {r['faculty']} — {name[:80]}")
                    continue
                converted.append({
                    "direction": code, "faculty": r["faculty"], "faculty_name": "", "group": name, "program": "",
                    "exams": "", "min_score": None, "form": form, "values": {("score", "budget"): r["score"]},
                    "by_faculty": True,
                })
            result.append(({"year": table["year"], "rows": converted, "problems": []}, self.source_url(t["source"])))
        return result

    def import_groups(self):
        parsed = []
        for t in read_csv(self.folder / "tables.csv"):
            if "sveden" in t["source"] or not (self.folder / t["file"]).exists():
                continue
            rows = self.table_rows(t)
            table = groups.parse(rows, self.table_title(t, rows), t["source"])
            if table is None:
                continue
            self.group_files.add(t["file"])  # таблицу с конкурсными группами общий разбор уже не читает
            if not table["rows"]:
                continue
            for problem in table["problems"]:
                self.note("Конкурсные группы: не всё понятно", f"{t['file']} ({t['source']}): {problem}")
            if self.source_url(t["source"]):
                parsed.append((table, self.source_url(t["source"])))
        parsed += self.name_tables()
        # Баллы в JSON страницы (ИТМО: abit.itmo.ru/bachelor — по направлениям за все годы)
        for name, url in self.sources.items():
            if name.startswith("page") and self.source_url(url) and (self.folder / name).exists():
                parsed += [(table, url) for table in jsonscores.tables((self.folder / name).read_bytes())]
        if not parsed:
            return
        if any(p.department for p in self.programs):
            # Вуз с кафедрами (Бауманка): конкурс — кафедра, такие таблицы читает общий разбор
            self.group_files = set()
            return
        self.groups_found = True
        # Последний год приёма — самый свежий год, по которому есть строки бакалавриата и специалитета
        # (у ИТМО в 2026 баллов ещё нет, но список направлений и испытаний уже свежий)
        years = [table["year"] for table, _ in parsed
                 if table["year"] and any(r["direction"][3:5] in ("03", "05") for r in table["rows"])]
        latest = max(years) if years else scoretables.last_campaign_year(self.scanned)

        # Группы приёма последнего года — из таблиц этого года (статистика, места, испытания).
        # Таблицы без года (старая страница испытаний) только дополняют их программами и предметами
        info = {}
        for table, url in sorted(parsed, key=lambda p: p[0]["year"] is None):
            if table["year"] not in (latest, None):
                continue
            for r in table["rows"]:
                if r["direction"][3:5] not in ("03", "05"):
                    continue
                group_key = (r["direction"], groups.key(r["group"]), r["form"] or "очная", faculty_key(r))
                if table["year"] is None and group_key not in info:
                    continue
                item = info.setdefault(group_key, {
                    "group": r["group"], "faculty": "", "faculty_name": "", "programs": [], "exams": [],
                    "exams_source": ""})
                item["faculty"] = item["faculty"] or r["faculty"]
                item["faculty_name"] = item["faculty_name"] or r["faculty_name"]
                if r["program"]:
                    item["programs"].append(r["program"])
                # Испытания — из первой таблицы, где они есть: у МФТИ строкой на группу («Математика,
                # физика/информатика, русский язык»), у ВШЭ строкой на предмет с минимальным баллом
                if r["exams"] and item["exams_source"] in ("", url):
                    item["exams"].append((r["exams"], r["min_score"]))
                    item["exams_source"] = url
                if r.get("subjects") and not item.get("subjects"):
                    item["subjects"], item["exams_source"] = r["subjects"], url
        self.current = set()
        for (direction, group_key, form, by_faculty), item in info.items():
            same = [p for p in self.by_direction.get(direction, [])
                    if not p.department and groups.key(p.name) == group_key and p.study_form == STUDY_FORMS[form]
                    and (not by_faculty or (p.faculty and groups.key(p.faculty.name) == by_faculty))]
            program = same[0] if same else None
            if program is None and self.create:
                program = self.create_program(direction, "", name=item["group"], form=form)
            if program is None:
                self.note("Конкурсные группы: конкурса нет в базе", f"{direction} {item['group']}")
                continue
            faculty = self.faculty(item["faculty"], item["faculty_name"])
            if faculty and program.faculty_id != faculty.pk:
                program.faculty = faculty
                program.save(update_fields=["faculty"])
            self.current.add(program.pk)
            for name in item["programs"]:
                self.group_of[(direction, program_key(name))] = program
            subjects = item.get("subjects") or group_subjects(item["exams"])
            if subjects:
                if len(subjects) >= 2:
                    self.group_exams.append({"direction": direction, "department": "", "programs": [program],
                                             "subjects": subjects, "source": item["exams_source"]})
        self.count(f"Конкурсных групп в приёме {latest}", len(self.current))

        # Баллы за все годы — только у групп последнего года (старые группы назывались иначе: «ФПМИ МИ»)
        done, missing = set(), set()
        fields = {"score": "score", "avg": "avg_score", "places": "places"}
        for table, url in sorted(parsed, key=lambda p: -(p[0]["year"] or 0)):
            if not table["year"]:
                continue
            for r in table["rows"]:
                if not r["values"] or r["direction"][3:5] not in ("03", "05"):
                    continue
                form = STUDY_FORMS[r["form"] or "очная"]
                same = [p for p in self.by_direction.get(r["direction"], [])
                        if p.pk in self.current and groups.key(p.name) == groups.key(r["group"])
                        and p.study_form == form
                        and (not faculty_key(r) or (p.faculty and groups.key(p.faculty.name) == faculty_key(r)))]
                if not same:
                    missing.add((table["year"], r["direction"], r["group"]))
                    continue
                for (kind, place_type), value in r["values"].items():
                    item = (same[0].pk, table["year"], place_type, kind)
                    if item in done:
                        continue
                    done.add(item)
                    if kind == "avg":
                        value = to_decimal(str(value))
                    self.save_score(same[0], {"year": table["year"], "place_type": place_type, "value": value,
                                              "source": url}, fields[kind],
                                    f"{r['direction']} {r['group']}")
        if missing:
            self.count(f"Конкурсные группы прошлых лет, которых нет в приёме {latest}", len(missing))
        self.remove_old_programs(latest)

    # ---------- PDF результатов приёма по программам → конкурсы и баллы ----------

    def load_documents(self):
        """Скачанные документы и страницы папки → [(имя файла, адрес, страницы текста)]. PDF-сканы пропускаются."""
        found = []
        for name, url in self.sources.items():
            if not name.startswith(("doc", "page")) or not self.source_url(url):
                continue
            try:
                found.append((name, url, features.document_pages((self.folder / name).read_bytes(), name)))
            except (OSError, ValueError) as e:
                if name.startswith("doc"):
                    self.note("Документы: не прочитаны", f"{name} ({url}): {e}")
        return found

    def program_name(self, direction, text):
        """«Прикладная математика и информатика Современное программирование» → «Современное программирование»."""
        return pdfresults.split_program(text, self.direction_names.get(direction, ()))

    def match_program(self, direction, name, form="", among=None):
        """Конкурс без кафедры по названию программы и форме обучения. among — искать только среди этих.
        Не нашли по точному названию — без «(с дополнительной квалификацией …)», если так находится ровно один.
        → (конкурс или None, как нашли)"""
        candidates = [p for p in self.by_direction.get(direction, []) if among is None or p.pk in among]
        wanted = STUDY_FORMS.get(form)
        if wanted:
            candidates = [p for p in candidates if p.study_form == wanted]
        key = pdfresults.normalize(name)
        same = [p for p in candidates if pdfresults.normalize(split_faculty(sveden.split_own_code(p.name)[1])[0]) == key]
        if same:
            return same[0], "exact"
        short = pdfresults.normalize(EXTRA_QUALIFICATION.sub("", name))
        loose = [p for p in candidates if pdfresults.normalize(EXTRA_QUALIFICATION.sub("", p.name)) == short]
        return (loose[0], "loose") if len(loose) == 1 else (None, "")

    def import_pdf_results(self):
        tables = []
        for name, url, pages in self.documents:
            if not name.startswith("doc"):
                continue
            table = pdfresults.results_table(pages)
            if table is None:
                continue
            for problem in table["problems"]:
                self.note("PDF результатов приёма: не всё понятно", f"{name} ({url}): {problem}")
            if table["year"] and table["rows"]:
                tables.append((table, url))
        if not tables:
            return
        tables.sort(key=lambda t: -t[0]["year"])
        latest = tables[0][0]["year"]
        self.note("PDF результатов приёма", ", ".join(f"{t['year']}: {len(t['rows'])} программ" for t, _ in tables))
        self.current = set()
        for table, url in tables:
            year = table["year"]
            for row in table["rows"]:
                name = self.program_name(row["direction"], row["text"])
                where = f"{row['direction']} {row['text'][:80]} ({row['form']}, {year})"
                if not name:
                    self.note("PDF результатов: не отделилось название программы от направления", where)
                    continue
                if year == latest:
                    program, how = self.match_program(row["direction"], name, row["form"])
                    if how == "loose":  # свежий год — только точное название: «Математика» без квалификации — старая программа
                        program, how = None, ""
                    if program is None and self.create:
                        program = self.create_program(row["direction"], "", name=name, form=row["form"])
                    if program is None:
                        self.note("PDF результатов: конкурса нет в базе", where)
                        continue
                    self.current.add(program.pk)
                else:  # старые годы — только история программ, которые есть в приёме последнего года
                    program, how = self.match_program(row["direction"], name, row["form"], among=self.current)
                    if program is None:
                        self.count(f"PDF результатов: программ прошлых лет, которых нет в приёме {latest}")
                        continue
                if how == "loose":
                    self.count("PDF результатов: строк, сопоставленных без «(с дополнительной квалификацией…)»")
                self.save_pdf_scores(program, row, year, url)
        self.count(f"Конкурсов в приёме {latest}", len(self.current))
        self.remove_old_programs(latest)

    def save_pdf_scores(self, program, row, year, url):
        for place_type in ("budget", "paid"):
            score, avg = row["values"].get(("score", place_type)), row["values"].get(("avg", place_type))
            mark = row["marks"].get(("score", place_type), "")
            if score is None and avg is None and not mark:
                continue
            item, _ = PassingScore.objects.get_or_create(
                program=program, year=year, place_type=place_type,
                defaults={"source_url": url, "checked_at": self.scanned},
            )
            if item.score is not None and score is not None and item.score != score:
                self.note("Баллы: в базе было другое — записано как в PDF",
                          f"{program.direction.code} {program.name[:60]}, {year}, {place_type}: было {item.score}, стало {score}")
            item.score, item.avg_score, item.mark = score, avg, "" if score is not None else mark
            item.source_url, item.checked_at = url, self.scanned
            item.save()
            self.count("Баллов из PDF записано")

    def remove_old_programs(self, latest):
        """Конкурсы без кафедры, которых нет в приёме последнего года, — старые программы из /sveden/
        (там перечислены и программы, на которых ещё учатся, но набора уже нет). Удаляются, только если
        у них нет ничего, что мог внести человек: баллов, описания, цены, ссылки. --keep-old — не удалять."""
        old = [p for p in self.programs if not p.department and p.pk not in self.current]
        if not old:
            return
        removable = [p for p in old if not p.description and not p.tuition_fee and not p.url and not p.scores.exists()]
        kept = [p for p in old if p not in removable]
        for p in kept:
            self.note(f"Конкурсы, которых нет в приёме {latest}, — оставлены (есть баллы или данные из админки)",
                      f"{p.direction.code} {p.name[:80]}")
        if self.options["keep_old"]:
            for p in removable:
                self.note(f"Конкурсы, которых нет в приёме {latest} (--keep-old: не удалены)", f"{p.direction.code} {p.name[:80]}")
            return
        for p in removable:
            p.delete()
        self.count(f"Удалено конкурсов, которых нет в приёме {latest} (старые программы из /sveden/)", len(removable))
        gone = {p.pk for p in removable}
        self.programs = [p for p in self.programs if p.pk not in gone]
        for index in (self.by_key, self.by_direction):
            for key in index:
                index[key] = [p for p in index[key] if p.pk not in gone]

    # ---------- programs.csv → программы обучения ----------

    def import_tracks(self):
        rows = sveden.undergraduate_tracks(read_csv(self.folder / "programs.csv"))
        if not rows:
            return
        source = self.source_url(self.sources.get("education.html", ""), "/sveden/education/")
        kept = set()
        for t in rows:
            if t["department"]:
                programs = self.find(t["direction"], t["department"], t["name"], faculty_wide=True)
            elif self.groups_found:
                programs = self.find_group(t)
            else:
                programs = self.find_without_department(t["direction"], t["name"])
            if not programs and self.current is not None and not t["department"]:
                self.count("Программ из /sveden/ без приёма в последнем году — конкурс не создан")
                continue
            if not programs and self.create:
                # Конкурс — кафедра на направлении; кафедры у вуза нет — сама программа
                created = self.create_program(t["direction"], t["department"],
                                              name="" if t["department"] else t["name"],
                                              direction_name=t["direction_name"], form=t["form"].lower())
                programs = [created] if created else []
            if not programs:
                self.note("Программы обучения без конкурса в базе — не записаны",
                          f"{t['code']} {t['department'] or '—'} {t['name'][:70]} ({t['section']})")
                continue
            program = programs[0]
            self.tidy_program(program, t["name"])
            code = track_code(t)
            track = Track.objects.filter(program__university=self.university, code=code).first() or Track(code=code)
            track.program = program
            track.name = t["name"][:500]
            track.department = t["department"][:50]
            track.duration = t["duration"][:50]
            track.is_pilot, track.is_industry, track.is_adapted = t["is_pilot"], t["is_industry"], t["is_adapted"]
            track.plan_url = quote(t["plan_url"], safe=":/?&=%#")[:500] if t["plan_url"].startswith("http") else ""
            track.source_url = source
            track.checked_at = self.scanned
            track.save()
            kept.add(track.pk)
        self.count("Программ обучения записано", len(kept))
        stale = Track.objects.filter(program__university=self.university).exclude(pk__in=kept)
        self.count("Устаревших программ обучения удалено", stale.delete()[0])

    # ---------- предметы ЕГЭ: таблицы и документы ----------

    def import_exams(self):
        if self.options["reset_exams"]:
            deleted = ProgramSubject.objects.filter(program__university=self.university).delete()[0]
            self.count("Предметов ЕГЭ стёрто перед загрузкой (--reset-exams)", deleted)
        found = list(self.group_exams)  # испытания конкурсных групп — уже с конкурсом
        for t in read_csv(self.folder / "tables.csv"):
            path = self.folder / t["file"]
            if not path.exists() or not self.source_url(t["source"]) or t["file"] in self.group_files:
                continue
            with open(path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            # «строка на предмет» (МИФИ) — иначе обычный разбор
            per_subject = exams.parse_subject_rows(rows, self.university.city)
            found += [{**r, "source": t["source"]} for r in per_subject or exams.parse_table(rows)]
        names = dict(Direction.objects.values_list("code", "name"))
        for name, url, pages in self.documents:
            # перечень испытаний по программам (СПбГУ) или таблица минимальных баллов по предметам (Бауманка)
            listed = exams.parse_list(pages) or exams.parse_matrix(pages)
            found += [{**r, "source": url} for r in listed or exams.parse_text(pages, names)]
        found += self.kcp_exams()
        if not found:
            return
        found.sort(key=lambda r: not r.get("text"))  # строки про одну программу точнее строк про направление
        subjects = {s.code: s for s in Subject.objects.all()}
        if not subjects:
            self.note("Предметы: справочник пуст — сначала python manage.py loaddata subjects")
            return
        done = {}
        for r in found:
            if r.get("programs"):
                programs = r["programs"]
            elif r.get("text"):  # строка про одну программу: ищем её конкурс по названию
                name = self.program_name(r["direction"], r["text"])
                program = self.match_program(r["direction"], name, r.get("form", ""), among=self.current)[0] if name else None
                if program is None:
                    self.note("Предметы: программы нет среди конкурсов вуза", f"{r['direction']} {r['text'][:80]}")
                    continue
                programs = [program]
            elif r["department"]:
                programs = self.find(r["direction"], r["department"])
            else:
                programs = self.by_direction.get(r["direction"], [])
            if not programs:
                if f"{r['direction']} ({r['source']})" not in self.report.get("Предметы: направления нет среди конкурсов вуза", []):
                    self.note("Предметы: направления нет среди конкурсов вуза", f"{r['direction']} ({r['source']})")
                continue
            for program in programs:
                if program.pk in done:
                    if done[program.pk] != r["subjects"]:
                        self.note("Предметы: источники расходятся — оставлен первый",
                                  f"{r['direction']} {program.department_code or program.name}")
                    continue
                done[program.pk] = r["subjects"]
                program.subjects.all().delete()
                groups = {}
                for code, score, group in r["subjects"]:
                    if code not in subjects:
                        continue
                    ProgramSubject.objects.create(
                        program=program, subject=subjects[code], min_score=score,
                        choice_group=groups.setdefault(group, len(groups) + 1) if group else None,
                    )
        self.count("Конкурсов с предметами ЕГЭ", len(done))

    def kcp_exams(self):
        """Перечень испытаний по программам (МГУ, kcp_bak.pdf) с минимальными баллами из minimum.pdf → строки как у
        import_exams, уже с конкурсами. Программу ищем по факультету, названию направления и программы; не нашли
        однозначно — не записываем и пишем в отчёт."""
        rules, listings = [], []
        for name, url, pages in self.documents:
            text = "\n".join(t for _, t in pages)
            if "Минимальное количество баллов, подтверждающее успешное" in text and "1.1." in text:
                rules = kcptables.parse_minimum(text)
            elif name.startswith("doc") and "приоритетности при ранжировании" in text and "Вступительные испытания" in text:
                try:
                    listings.append((url, kcptables.parse_kcp((self.folder / name).read_bytes())))
                except (OSError, ValueError) as e:
                    self.note("Предметы МГУ: перечень не прочитан", f"{url}: {e}")
        by_name = {}
        for code, names in self.direction_names.items():
            if code[3:5] in ("03", "05"):
                for n in names:
                    by_name.setdefault(nametables.key(n), set()).add(code)
        found = []
        for url, listing in listings:
            for problem in listing["problems"]:
                self.note("Предметы МГУ: страница перечня не разобрана", problem[:200])
            for row in listing["rows"]:
                if re.match(r"филиал", row["faculty"], re.IGNORECASE):
                    continue
                direction_name, program_names = kcptables.row_names(row["text"])
                label = f"{row['faculty']} — {direction_name} {program_names}"[:200]
                faculty = kcptables.stem(row["faculty"])
                candidates = [p for c in by_name.get(nametables.key(direction_name), ())
                              for p in self.by_direction.get(c, []) if p.faculty and kcptables.stem(p.faculty.name) == faculty]
                # Конкурс, названный как направление («Лингвистика», «История (группа образовательных программ)»):
                # программы перечня («Межкультурная коммуникация») учатся внутри него
                general = [p for p in candidates
                           if kcptables.stem(re.sub(r"\(.*?\)", "", p.name)) == kcptables.stem(direction_name)]
                if program_names:
                    wanted = {kcptables.stem(n) for n in program_names}
                    exact = [p for p in candidates if kcptables.stem(p.name) in wanted]
                    partial = [p for p in candidates if any(w in kcptables.stem(p.name) for w in wanted)]
                    candidates = exact or partial or general or (candidates if len(candidates) == 1 else [])
                else:
                    candidates = general or (candidates if len(candidates) == 1 else [])
                if len(candidates) != 1:
                    self.note("Предметы МГУ: не нашёл единственный конкурс — не записаны", label)
                    continue
                ege, dvi = kcptables.minimum_for(rules, row["faculty"], direction_name)
                subjects = [(code, dvi if kind == "ДВИ" else ege.get(subject), group)
                            for code, group, subject, kind in row["exams"]]
                found.append({"direction": candidates[0].direction.code, "department": "", "subjects": subjects,
                              "programs": candidates, "source": url})
        return found

    # ---------- admission.csv → результаты приёма ----------

    def import_admission(self):
        self.cities = {c.lower() for c in University.objects.values_list("city", flat=True)} | {
            "москва", "санкт-петербург", "нижний новгород", "пермь", "калуга", "мытищи", "ташкент"}
        # PDF раздела /sveden/ («Информация о результатах приёма за 2025 год») — год написан в заголовке
        for name, url, pages in self.documents:
            table = pdfresults.admission_table(pages) if name.startswith("doc") else None
            if table is None:
                continue
            # ВШЭ выкладывает по документу на кампус, первая строка — город: чужие кампусы не наши
            first_line = pages[0][1].strip().split("\n", 1)[0].strip()
            if first_line.lower() in self.cities and first_line.lower() != (self.university.city or "").lower():
                self.note("Результаты приёма в PDF: другой город (филиал, кампус) — пропущены", f"{name}: {first_line}")
                continue
            if not any(r["direction"][3:5] in ("03", "05") for r in table["rows"]):
                continue  # аспирантура, магистратура
            year, note = table["year"], ""
            if not year:  # МФТИ: «Результаты приёма от 14.10.2026» — года в заголовке нет
                year = self.options["admission_year"] or scoretables.last_campaign_year(self.scanned)
                note = (f"в документе года нет — взят год последней приёмной кампании на дату сбора "
                        f"({self.scanned:%d.%m.%Y})")
                self.note("Год результатов приёма", f"{name}: {year} — {note}. Другой год: --admission-year")
            for r in table["rows"]:
                if r["direction"][3:5] in ("03", "05"):
                    self.save_admission(r, year, note, url)

        rows = [r for r in read_csv(self.folder / "admission.csv") if r["direction"][3:5] in ("03", "05")]
        if not rows:
            return
        if self.options["admission_year"]:
            year, note = self.options["admission_year"], ""
        else:
            year = scoretables.last_campaign_year(self.scanned)
            note = (f"в таблице вуза года нет — взят год последней приёмной кампании на дату сбора "
                    f"({self.scanned:%d.%m.%Y})")
            self.note("Год результатов приёма", f"{year} — {note}. Другой год: --admission-year")
        source = self.source_url(self.sources.get("education.html", ""), "/sveden/education/")
        for r in rows:
            self.save_admission(r, year, note, source)

    def save_admission(self, r, year, note, source):
        direction = self.direction(r["direction"], r["direction_name"])
        if direction is None:
            self.note("Направления нет в справочнике — результат приёма пропущен", f"{r['direction']} {r['direction_name']}")
            return
        AdmissionResult.objects.update_or_create(
            university=self.university, direction=direction, year=year, form=r["form"][:50],
            defaults={
                "year_note": note, "federal": to_int(r["federal"]), "regional": to_int(r["regional"]),
                "local": to_int(r["local"]), "paid": to_int(r["paid"]),
                "avg_budget": to_decimal(r["avg_budget"]), "avg_paid": to_decimal(r["avg_paid"]),
                "avg_raw": r["avg"][:100], "source_url": source, "checked_at": self.scanned,
            },
        )
        self.count("Результатов приёма записано")

    # ---------- таблицы страниц → баллы, места, цены ----------

    def import_tables(self):
        tables = read_csv(self.folder / "tables.csv")
        records = []
        for t in tables:
            source = t["source"]
            if "sveden/education" in source or t["file"] in self.group_files:
                continue  # программы и результаты приёма — из programs/admission.csv, группы — import_groups
            path = self.folder / t["file"]
            if not path.exists():
                continue
            with open(path, encoding="utf-8-sig", newline="") as f:
                rows = list(csv.reader(f))
            result = scoretables.interpret(rows, self.table_title(t, rows), year=self.options["year"])
            for problem in result["problems"]:
                self.note("Таблицы: не всё понятно", f"{t['file']} ({source}): {problem}")
            if result["columns"]:
                described = ", ".join(
                    f"{c['label'][:30]} → {c['kind']}/{c['place_type']}/{c['year'] or 'без года'}"
                    + (f" (год: {c['year_from']})" if c["year_from"] not in ("шапка", "") else "")
                    for c in result["columns"][:6]
                )
                self.note("Таблицы: как прочитаны", f"{t['file']}: {described}{' …' if len(result['columns']) > 6 else ''}")
            url = self.source_url(source)
            records += [{**r, "source": url} for r in result["records"] if url]
        if records:
            self.apply_records(records)

    def apply_records(self, records):
        # Сначала точные строки (с кафедрой), потом общие по направлению: общие только дополняют
        records.sort(key=lambda r: r["department"] == "")
        assigned, prices, missing = {}, {}, {}
        # Строка «итого по направлению», под которой в той же таблице идут строки кафедр, — не потеря
        with_departments = {(r["source"], r["direction"]) for r in records if r["department"]}
        # Новый конкурс создаём только по строкам самого свежего года таблицы: исторические строки
        # (ИУ6 на 09.03.03 в 2020–2022) — это конкурсы, которых больше нет
        latest = {}
        for r in records:
            if r["year"]:
                latest[r["source"]] = max(latest.get(r["source"], 0), r["year"])
        for r in records:
            where = f"{r['direction']} {r['department'] or '(направление целиком)'}"
            if r["kind"] == "price":
                for p in self.by_direction.get(r["direction"], []):  # цена — у направления, одна на все конкурсы
                    prices.setdefault(p.pk, (p, r["value"], r["source"]))
                continue
            programs = self.find(r["direction"], r["department"])
            # Вуз без конкурсов в базе и без кафедр в таблице (МИФИ: балл на направление) — конкурс на направление
            fresh = self.create and r["year"] == latest.get(r["source"])
            if not programs and fresh and (r["department"] or not self.by_direction.get(r["direction"])):
                created = self.create_program(r["direction"], r["department"],
                                              direction_name=r.get("direction_name", ""))
                programs = [created] if created else []
            if not programs:
                many = len(self.by_direction.get(r["direction"], []))
                reason = (f"в таблице нет кафедры, а конкурсов направления в базе {many}" if not r["department"] and many
                          else "такого конкурса в базе нет" if not self.create or not r["department"]
                          else "конкурса нет в свежем году таблицы — старый конкурс не создаю")
                if r["department"] or (r["source"], r["direction"]) not in with_departments:
                    missing.setdefault(f"{where}: {reason}", set()).add(r["year"])
                continue
            field = {"score": "score", "avg": "avg_score", "places": "places"}[r["kind"]]
            for p in programs:
                key = (p.pk, r["year"], r["place_type"], field)
                if key in assigned:
                    old_value, old_precise = assigned[key]
                    if old_value != r["value"] and old_precise == bool(r["department"]):
                        self.note("Баллы: две таблицы расходятся — оставлено первое значение",
                                  f"{where}, {r['year']}, {r['place_type']}, {field}: {old_value} и {r['value']}")
                    continue
                assigned[key] = (r["value"], bool(r["department"]))
                self.save_score(p, r, field, where)

        for line, years in missing.items():
            self.note("Баллы: строки без конкурса — не записаны",
                      f"{line} (годы: {', '.join(str(y) for y in sorted(years))})")

        for p, value, source in prices.values():
            if p.tuition_fee != value:
                if p.tuition_fee:
                    self.note("Цена изменилась", f"{p.direction.code} {p.department_code or p.name}: было {p.tuition_fee}, стало {value}")
                p.tuition_fee = value
                p.save(update_fields=["tuition_fee"])
                self.count("Цен записано")

    def save_score(self, program, r, field, where):
        score, created = PassingScore.objects.get_or_create(
            program=program, year=r["year"], place_type=r["place_type"],
            defaults={"source_url": r["source"], "checked_at": self.scanned},
        )
        old = getattr(score, field)
        if old == r["value"] and not created:
            return
        if old is not None and old != r["value"]:
            self.note("Баллы: в базе было другое — записано как на сайте",
                      f"{where}, {r['year']}, {score.get_place_type_display().lower()}, {field}: было {old}, стало {r['value']}")
        setattr(score, field, r["value"])
        if field == "score":
            score.mark = ""
        score.source_url = r["source"]
        score.checked_at = self.scanned
        score.save()
        self.count("Баллов и мест записано")

    # ---------- features.csv → особенности ----------

    def import_features(self):
        rows = read_csv(self.folder / "features.csv")
        if not rows:
            return
        known = {f.code: f for f in Feature.objects.all()}
        touched = set()
        for r in rows:
            feature = known.get(r["feature"])
            url = self.source_url(r["source"])
            if feature is None or not url:
                self.note("Особенности: пропущены", f"{r['feature']}: {'нет в справочнике' if feature is None else 'нет ссылки на источник'}")
                continue
            values = {"quote": r["quote"], "location": r["location"][:100], "source_url": url[:500],
                      "checked_at": self.scanned, "status": PENDING}
            codes = r["codes"].split()
            if not codes:
                key = ("university", feature.pk)
                if key in touched:
                    continue
                existing = UniversityFeature.objects.filter(university=self.university, feature=feature).first()
                if existing and existing.status != PENDING:
                    continue  # человек уже решил
                UniversityFeature.objects.update_or_create(university=self.university, feature=feature, defaults=values)
                touched.add(key)
                self.count("Особенностей вуза на проверку")
                continue
            for code in codes:
                for program in self.by_direction.get(code, []):
                    key = (program.pk, feature.pk)
                    if key in touched:
                        continue
                    existing = ProgramFeature.objects.filter(program=program, feature=feature).first()
                    if existing and existing.status != PENDING:
                        continue
                    ProgramFeature.objects.update_or_create(program=program, feature=feature, defaults=values)
                    touched.add(key)
                    self.count("Особенностей конкурсов на проверку")

    # ---------- partners.csv → партнёрские программы ----------

    def import_partners(self):
        rows = read_csv(self.folder / "partners.csv")
        touched = set()
        for r in rows:
            name, url = r["feature"], self.source_url(r["source"])
            if name in NOT_PARTNERS or not url:
                continue
            partner, _ = Partner.objects.get_or_create(name=name)
            partnership = Partnership.objects.filter(
                university=self.university, partner=partner, kind=Partnership.Kind.OTHER,
            ).first()
            if partnership is None:
                partnership = Partnership(university=self.university, partner=partner, kind=Partnership.Kind.OTHER,
                                          status=PENDING, title=f"{name}: упоминание на сайте вуза")
            elif partnership.status != PENDING or partnership.pk in touched:
                continue
            partnership.quote, partnership.source_url, partnership.checked_at = r["quote"], url[:500], self.scanned
            partnership.save()
            touched.add(partnership.pk)
            for code in r["codes"].split():
                partnership.programs.add(*self.by_direction.get(code, []))
        if touched:
            self.count("Партнёров на проверку", len(touched))

    # ---------- отчёт ----------

    def print_report(self):
        out = self.stdout.write
        out(f"{self.university} ← {self.folder} (собрано {self.scanned:%d.%m.%Y})")
        for title, value in self.report.items():
            if isinstance(value, int):
                out(f"  {title}: {value}")
        for title, value in self.report.items():
            if isinstance(value, list) and value:
                out(self.style.WARNING(f"\n{title} ({len(value)}):"))
                for line in value[:40]:
                    out(f"  {line}")
                if len(value) > 40:
                    out(f"  … и ещё {len(value) - 40}")
        if self.options["dry_run"]:
            out(self.style.WARNING("\nПРОВЕРКА: ничего не сохранено. Запустите без --dry-run, чтобы записать."))
        else:
            out(self.style.SUCCESS("\nСохранено. Особенности и партнёров проверьте в админке: «Сбор данных»."))
