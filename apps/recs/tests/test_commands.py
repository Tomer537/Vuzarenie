"""Команда recs_explain (план, 10.6)."""
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError

from apps.accounts.models import Favorite, User
from apps.podbor.models import SavedProgram
from apps.quiz.models import QuizResult
from apps.recs.store import UserStore

from .test_scoring import SAFE, ScoringTestCase


class ExplainTests(ScoringTestCase):
    def explain(self, email):
        out = StringIO()
        call_command("recs_explain", email, stdout=out)
        return out.getvalue()

    def test_full_profile(self):
        user = User.objects.create_user(email="Full@example.com", password="pass12345!")
        QuizResult.objects.create(user=user, scores={
            "artistic": 88, "realistic": 62, "social": 62, "conventional": 62, "enterprising": 62, "investigative": 50,
        })
        UserStore(user).set("physics", "on", "manual")
        UserStore(user).set("design", "off", "manual")
        program = self.program(self.a, self.phys, "Общая физика", SAFE)
        self.program(self.b, self.phys, "Физика Б")
        SavedProgram.objects.create(user=user, program=program)
        Favorite.objects.create(user=user, university=self.b)

        text = self.explain("full@example.com")  # регистр email не важен
        self.assertIn("Сильные типы: artistic", text)
        self.assertIn("physics", text)
        self.assertIn("отмечено вами 1.00, программа в списке 0.30, лайкнутый вуз 0.05", text)
        self.assertIn("off / manual", text)
        self.assertIn("Общая физика", text)
        self.assertIn("Топ-5 вузов", text)
        self.assertIn("Режим: confirm — Уже в вашем списке", text)  # единственное направление уже в списке

    def test_empty_profile(self):
        User.objects.create_user(email="new@example.com", password="pass12345!")
        text = self.explain("new@example.com")
        self.assertIn("Тест: не пройден", text)
        self.assertIn("Сигналов нет", text)
        self.assertIn("Режим: empty", text)

    def test_unknown_email(self):
        with self.assertRaises(CommandError):
            self.explain("nobody@example.com")
