"""Четыре тестовых персонажа для калибровки (план, раздел 13). Только при DEBUG=True.

    python manage.py recs_personas          # создать (заново) и напечатать recs_explain каждого
    python manage.py recs_personas --clear  # удалить

Персонажи собираются на текущих данных: программы для «Моего списка» берутся из базы
по областям (сначала те, у кого есть проходные). Войти под ними нельзя — пароля нет,
смотреть их выдачу — через recs_explain. Проценты теста и баллы здесь — данные персонажей,
а не коэффициенты: все числа рекомендаций — в weights.py.
"""
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import Favorite
from apps.catalog.models import Program, University
from apps.podbor.models import SavedProgram
from apps.podbor.services import save_user_exams
from apps.quiz import services as quiz_services
from apps.quiz.models import QuizResult
from apps.recs.interests import apply_quiz
from apps.recs.store import UserStore

PERSONAS = [
    {
        "email": "persona-tech@navigator.local",
        "name": "Технарь",
        "about": "технарь с высокими баллами: тест исследователь и практик, сам отметил IT и физику",
        "quiz": {"investigative": 92, "realistic": 88, "conventional": 70, "enterprising": 45, "artistic": 40, "social": 35},
        "exams": {"russian": 88, "math": 94, "physics": 90, "informatics": 95},
        "manual": ["it", "physics"],
        "saved": {"it": 2, "physics": 1},
        "extra_likes": [],
    },
    {
        "email": "persona-hum@navigator.local",
        "name": "Гуманитарий",
        "about": "гуманитарий со средними баллами: тест творец и социальный, сам отметил филологию",
        "quiz": {"artistic": 90, "social": 85, "enterprising": 60, "conventional": 50, "investigative": 45, "realistic": 30},
        "exams": {"russian": 78, "literature": 72, "history": 70, "social": 74, "foreign": 75},
        "manual": ["philology"],
        "saved": {"design": 1, "psychology": 1},
        "extra_likes": ["herzen"],
    },
    {
        "email": "persona-unsure@navigator.local",
        "name": "Не знаю",
        "about": "не знает, чего хочет: плоский тест, без лайков и списка",
        "quiz": {"realistic": 68, "investigative": 66, "artistic": 65, "social": 64, "enterprising": 63, "conventional": 62},
        "exams": {"russian": 72, "math": 68, "social": 70},
        "manual": [],
        "saved": {},
        "extra_likes": [],
    },
    {
        "email": "persona-mixed@navigator.local",
        "name": "Противоречивый",
        "about": "противоречивый: тест творец, а сохраняет экономику",
        "quiz": {"artistic": 90, "social": 55, "realistic": 55, "investigative": 55, "enterprising": 55, "conventional": 50},
        "exams": {"russian": 82, "math": 80, "social": 76},
        "manual": [],
        "saved": {"economics": 3},
        "extra_likes": [],
    },
]


def programs_of_area(code, count):
    """Первые count программ области: сначала с проходными, потом по вузу и названию."""
    area = next(a for a in quiz_services.all_areas() if a.code == code)
    programs = Program.objects.filter(area.direction_filter("direction__code")).select_related("university")
    with_scores = set(programs.filter(scores__score__isnull=False).values_list("id", flat=True))
    ordered = sorted(programs, key=lambda p: (p.id not in with_scores, p.university.slug, p.name))
    return ordered[:count]


class Command(BaseCommand):
    help = "Создать четырёх тестовых персонажей и показать их рекомендации (только DEBUG)"

    def add_arguments(self, parser):
        parser.add_argument("--clear", action="store_true", help="удалить персонажей")

    def handle(self, *args, clear=False, **options):
        if not settings.DEBUG:
            raise CommandError("Только при DEBUG=True: команда создаёт тестовых пользователей.")
        users = get_user_model().objects
        deleted, _ = users.filter(email__in=[p["email"] for p in PERSONAS]).delete()
        if clear:
            self.stdout.write(self.style.SUCCESS(f"Персонажи удалены (записей: {deleted})."))
            return

        for persona in PERSONAS:
            user = users.create_user(email=persona["email"], password=None, name=persona["name"])
            QuizResult.objects.create(user=user, scores=persona["quiz"])
            save_user_exams(user, persona["exams"])
            store = UserStore(user)
            apply_quiz(store, persona["quiz"])
            for code in persona["manual"]:
                store.set(code, "on", "manual")
            liked = set(persona["extra_likes"])
            for code, count in persona["saved"].items():
                for program in programs_of_area(code, count):
                    SavedProgram.objects.create(user=user, program=program)
                    liked.add(program.university.slug)
            for university in University.objects.filter(slug__in=liked):  # вуза нет в базе — пропускаем
                Favorite.objects.create(user=user, university=university)

        for persona in PERSONAS:
            self.stdout.write("")
            self.stdout.write(self.style.SUCCESS(f"########## {persona['name']} — {persona['about']}"))
            call_command("recs_explain", persona["email"], stdout=self.stdout)
        self.stdout.write("")
        self.stdout.write("Удалить персонажей: python manage.py recs_personas --clear")
