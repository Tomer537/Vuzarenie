"""Демо-данные Бауманки для вёрстки вкладки «Программы»: факультеты, кафедры, программы. Без баллов.

    python manage.py demo_bmstu          # добавить (или обновить)
    python manage.py demo_bmstu --clear  # убрать

КАФЕДРЫ ПРОСТАВЛЕНЫ ПО ПАМЯТИ — для проверки вёрстки, не для сайта. Перед запуском сайта
сверить с bmstu.ru (приёмная комиссия) и внести настоящие данные.

Что делает:
  - создаёт 7 факультетов Бауманки;
  - программам Бауманки из data/programs.csv ставит факультет и кафедру (баллы не трогает);
  - добавляет 3 программы ИУ (ИУ6, ИУ7, ИУ9) с пустым названием — подставится направление;
    у них url = DEMO_SOURCE, по нему --clear их и удаляет;
  - одну программу (24.05.06) оставляет без факультета — проверить группу «Другие программы»;
  - у ИБМ кафедры нет — проверить строку без кафедры внутри факультета.
Работает только при DEBUG=True.
"""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.catalog.models import Direction, Faculty, Program, University

DEMO_SOURCE = "https://navigator.example/demo-bmstu"
SLUG = "bmstu"

# (сокращение, название, порядок)
FACULTIES = [
    ("ИУ", "Информатика и системы управления", 1),
    ("ФН", "Фундаментальные науки", 2),
    ("СМ", "Специальное машиностроение", 3),
    ("Э", "Энергомашиностроение", 4),
    ("РК", "Робототехника и комплексная автоматизация", 5),
    ("МТ", "Машиностроительные технологии", 6),
    ("ИБМ", "Инженерный бизнес и менеджмент", 7),
]

# Программы из data/programs.csv: (код направления, название, факультет, кафедра)
EXISTING = [
    ("10.05.03", "Обеспечение информационной безопасности автоматизированных систем", "ИУ", "ИУ8 - Информационная безопасность"),
    ("01.03.04", "Математическое моделирование, вычислительные технологии и искусственный интеллект", "ФН", "ФН2 - Прикладная математика"),
    ("24.03.01", "Композитные конструкции ракет и космических аппаратов", "СМ", "СМ13 - Ракетно-космические композитные конструкции"),
    ("15.03.06", "Проектирование и интеллектуальное управление робототехническими системами", "СМ", "СМ7 - Робототехнические системы и мехатроника"),
    ("24.05.02", "Электроракетные двигатели и энергоустановки космических аппаратов", "Э", "Э2 - Плазменные энергетические установки"),
    ("14.05.01", "Конструирование ядерных реакторов и технологических установок", "Э", "Э7 - Ядерные реакторы и установки"),
    ("15.03.04", "Цифровые технологии в автоматизации производства", "РК", "РК9 - Компьютерные системы автоматизации производства"),
    ("28.03.02", "Наноинженерия в машиностроении", "МТ", "МТ11 - Электронные технологии в машиностроении"),
    ("38.03.05", "Технологии электронного бизнеса", "ИБМ", ""),  # факультет есть, кафедры нет
    # 24.05.06 не трогаем: остаётся без факультета → «Другие программы»
]

# Новые программы: (код направления, факультет, кафедра, срок, ₽ в год). Название пустое → направление
NEW = [
    ("09.03.01", "ИУ", "ИУ6 - Компьютерные системы и сети", 4, 529000),
    ("09.03.04", "ИУ", "ИУ7 - Программное обеспечение ЭВМ и информационные технологии", 4, 529000),
    ("01.03.02", "ИУ", "ИУ9 - Теоретическая информатика и компьютерные технологии", 4, 529000),
]


class Command(BaseCommand):
    help = "Демо-факультеты и кафедры Бауманки для вёрстки (без баллов); --clear — убрать"

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="Удалить демо-данные")

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Демо-данные только для разработки (DEBUG=True).")
        try:
            bmstu = University.objects.get(slug=SLUG)
        except University.DoesNotExist:
            raise CommandError("Нет вуза bmstu. Сначала: python manage.py import_csv data/universities.csv")

        if options["clear"]:
            self.clear(bmstu)
            return

        faculties = {}
        for short, name, position in FACULTIES:
            faculties[short], _ = Faculty.objects.update_or_create(
                university=bmstu, name=name, defaults={"short_name": short, "position": position},
            )

        updated, missing = 0, []
        for code, name, faculty, department in EXISTING:
            n = Program.objects.filter(university=bmstu, direction__code=code, name=name).update(
                faculty=faculties[faculty], department=department,
            )
            updated += n
            if not n:
                missing.append(f"{code} {name}")

        created = 0
        for code, faculty, department, years, fee in NEW:
            direction = Direction.objects.get(code=code)
            program = Program.objects.filter(university=bmstu, direction=direction, department=department).first()
            if program is None:
                program = Program(university=bmstu, direction=direction, department=department)
                created += 1
            program.faculty = faculties[faculty]
            program.duration_years = years
            program.tuition_fee = fee
            program.url = DEMO_SOURCE
            program.save()  # пустое название → название направления (Program.save)

        self.stdout.write(self.style.SUCCESS(
            f"Бауманка: факультетов {len(faculties)}, программам проставлено {updated}, новых программ {created}"
        ))
        for m in missing:
            self.stdout.write(self.style.WARNING(f"нет программы: {m} (import_csv data/programs.csv?)"))

    def clear(self, bmstu):
        programs, _ = Program.objects.filter(university=bmstu, url=DEMO_SOURCE).delete()
        reset = Program.objects.filter(
            university=bmstu, name__in=[name for _, name, _, _ in EXISTING],
        ).update(department="")
        faculties, _ = Faculty.objects.filter(university=bmstu).delete()  # у программ факультет станет пустым
        self.stdout.write(self.style.SUCCESS(
            f"Удалено: программ {programs}, факультетов {faculties}; кафедра очищена у {reset}"
        ))
