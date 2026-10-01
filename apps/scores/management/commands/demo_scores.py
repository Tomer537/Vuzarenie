"""Демо-данные для вёрстки: предметы ЕГЭ и проходные баллы за 2023–2025 у ~20 программ.

    python manage.py demo_scores          # добавить (или обновить) демо-данные
    python manage.py demo_scores --clear  # убрать их

ЧИСЛА ВЫДУМАНЫ — только чтобы на вёрстке были видны все группы подбора и графики.
У демо-записей источник DEMO_SOURCE, поэтому:
  - их видно в админке (фильтр по источнику);
  - export_scores их не выгружает;
  - команда работает только при DEBUG=True.
Настоящие баллы вносятся в админке с реальным источником и выгружаются export_scores.
"""
from datetime import date

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.catalog.models import Program
from apps.scores.models import PassingScore, ProgramSubject, Subject

DEMO_SOURCE = "https://navigator.example/demo-data"

# Предметы: обязательные строкой, «один на выбор» — кортежем
IT = ["russian", "math", ("informatics", "physics")]
PHYS = ["russian", "math", "physics"]
ECON = ["russian", "math", ("social", "foreign", "informatics")]
LAW = ["russian", "social", ("history", "foreign")]
MED = ["russian", "chemistry", "biology"]

# (вуз, код направления, название программы, предметы,
#  бюджет {год: (балл, места)}, платное {год: балл} или None)
DEMO = [
    ("itmo", "09.03.04", "Нейротехнологии и программирование", IT,
     {2023: (285, 55), 2024: (289, 55), 2025: (293, 55)}, {2023: 200, 2024: 210, 2025: 215}),
    ("itmo", "01.03.02", "Компьютерные технологии", IT,
     {2023: (298, 70), 2024: (300, 70), 2025: (301, 70)}, None),
    ("itmo", "12.03.01", "Робототехника и искусственный интеллект", IT,
     {2023: (255, 60), 2024: (262, 60), 2025: (268, 58)}, {2023: 180, 2024: 185, 2025: 190}),
    ("itmo", "38.03.05", "Бизнес-информатика и управление на основе данных", ECON,
     {2023: (258, 25), 2024: (262, 25), 2025: (270, 25)}, {2023: 200, 2024: 205, 2025: 210}),
    ("mipt", "09.03.01", "Программная инженерия", IT,
     {2023: (290, 40), 2024: (293, 40), 2025: (295, 40)}, None),
    ("mipt", "03.03.01", "Общая и прикладная физика", PHYS,
     {2023: (270, 120), 2024: (276, 120), 2025: (280, 115)}, {2023: 230, 2024: 235, 2025: 240}),
    ("hse", "38.03.01", "Мировая экономика", ECON,
     {2023: (285, 30), 2024: (288, 30), 2025: (292, 30)}, {2023: 230, 2024: 240, 2025: 245}),
    ("hse", "40.03.01", "Юриспруденция. Частное право и экономика", LAW,
     {2023: (283, 25), 2024: (287, 25), 2025: (290, 25)}, None),
    ("hse", "37.03.01", "Психология. Психологическое консультирование", ["russian", "biology", ("math", "social")],
     {2023: (270, 20), 2024: (272, 20), 2025: (275, 20)}, {2023: 210, 2024: 215, 2025: 220}),
    ("hse", "54.03.01", "Дизайн. Анимация, CGI и визуальные эффекты", ["russian", "literature", "creative"],
     {2023: (240, 10), 2024: (245, 10), 2025: (250, 10)}, {2023: 180, 2024: 185, 2025: 190}),
    ("mgu", "01.03.02", "Прикладная математика и информатика", ["russian", "math", ("physics", "informatics"), "dvi"],
     {2023: (380, 20), 2024: (385, 20), 2025: (388, 20)}, None),
    ("spbu", "38.03.01", "Экономико-математические методы", ECON,
     {2023: (275, 35), 2024: (280, 35), 2025: (284, 33)}, {2023: 200, 2024: 210, 2025: 215}),
    ("spbu", "38.03.05", "Бизнес-информатика", ECON,
     {2023: (262, 30), 2024: (268, 30), 2025: (272, 30)}, None),
    ("nsu", "02.03.01", "Системное программирование", IT,
     {2023: (220, 50), 2024: (228, 50), 2025: (235, 50)}, {2023: 170, 2024: 175, 2025: 180}),
    ("nsu", "38.03.02", "Менеджмент", ["russian", "social", ("math", "foreign")],
     {2023: (210, 15), 2024: (215, 15), 2025: (220, 15)}, {2023: 160, 2024: 165, 2025: 170}),
    ("mephi", "09.03.03", "Мобильные и адаптивные приложения", IT,
     {2023: (240, 25), 2024: (248, 25), 2025: (255, 25)}, {2023: 180, 2024: 185, 2025: 190}),
    ("mephi", "10.03.01", "Безопасность компьютерных систем", IT,
     {2023: (250, 30), 2024: (256, 30), 2025: (262, 30)}, None),
    ("mephi", "14.05.02", "Проектирование и эксплуатация атомных станций", PHYS,
     {2023: (215, 60), 2024: (222, 60), 2025: (230, 60)}, None),
    ("kpfu", "01.03.02", "Прикладная математика и информатика", IT,
     {2023: (245, 45), 2024: (252, 45), 2025: (258, 45)}, {2023: 170, 2024: 180, 2025: 185}),
    ("kpfu", "31.05.01", "Лечебное дело", MED,
     {2023: (255, 80), 2024: (260, 80), 2025: (265, 80)}, {2023: 190, 2024: 195, 2025: 200}),
    ("tsu", "40.03.01", "Юриспруденция", LAW,
     {2023: (230, 20), 2024: (238, 20), 2025: (245, 20)}, {2023: 170, 2024: 175, 2025: 180}),
    ("tsu", "10.05.01", "Безопасность компьютерных систем", IT,
     {2023: (215, 25), 2024: (225, 25), 2025: (232, 25)}, None),
]


def demo_program_ids():
    """Программы, у которых есть демо-баллы."""
    return set(PassingScore.objects.filter(source_url=DEMO_SOURCE).values_list("program_id", flat=True))


class Command(BaseCommand):
    help = "Добавить демо-данные (выдуманные баллы и предметы) для вёрстки; --clear — убрать"

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Удалить демо-данные")

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Демо-данные только для разработки (DEBUG=True).")

        if options["clear"]:
            ids = demo_program_ids()
            subjects, _ = ProgramSubject.objects.filter(program_id__in=ids).delete()
            scores, _ = PassingScore.objects.filter(source_url=DEMO_SOURCE).delete()
            self.stdout.write(self.style.SUCCESS(f"Удалено: баллов {scores}, предметов программ {subjects}"))
            return

        subjects = {s.code: s for s in Subject.objects.all()}
        if not subjects:
            raise CommandError("Нет предметов. Сначала: python manage.py loaddata subjects")

        done, missing = 0, []
        for slug, code, name, exams, budget, paid in DEMO:
            try:
                program = Program.objects.get_by_natural_key(slug, code, name)
            except Program.DoesNotExist:
                missing.append(f"{slug} {code} {name}")
                continue

            # Предметы заменяем целиком: обязательные без группы, «на выбор» — группа 1
            program.subjects.all().delete()
            for item in exams:
                group = 1 if isinstance(item, tuple) else None
                for subject_code in (item if isinstance(item, tuple) else (item,)):
                    ProgramSubject.objects.create(program=program, subject=subjects[subject_code], choice_group=group)

            rows = [("budget", year, score, places) for year, (score, places) in budget.items()]
            rows += [("paid", year, score, None) for year, score in (paid or {}).items()]
            for place_type, year, score, places in rows:
                PassingScore.objects.update_or_create(
                    program=program, year=year, place_type=place_type,
                    defaults={"score": score, "places": places,
                              "source_url": DEMO_SOURCE, "checked_at": date.today()},
                )
            done += 1

        self.stdout.write(self.style.SUCCESS(f"Демо-данные: программ {done} из {len(DEMO)}"))
        for m in missing:
            self.stdout.write(self.style.WARNING(f"нет программы: {m} (import_csv data/programs.csv?)"))
