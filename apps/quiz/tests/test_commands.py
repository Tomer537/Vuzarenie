import random
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from apps.accounts.models import User

from ..bank import load_bank
from ..models import QuizItem, QuizResult
from ..simulate import one_type, play


class QuizExplainTests(TestCase):
    fixtures = ["quiz", "quiz_items"]

    def setUp(self):
        self.user = User.objects.create_user(email="a@a.ru", password="pass12345!")
        bank = load_bank()
        rng = random.Random(1)
        snap, self.answers, _ = play(bank, 77, one_type(bank, rng, 1), rng)
        r = snap.result
        self.result = QuizResult.objects.create(
            user=self.user, scores=r.type_scores, area_scores=r.area_scores, top_types=r.top_types,
            top_areas=r.top_areas, consistency=r.consistency, confidence=r.confidence, reason=r.reason,
            questions_count=r.questions_count, seed=77, answers=self.answers,
        )

    def explain(self, who):
        out = StringIO()
        call_command("quiz_explain", who, stdout=out)
        return out.getvalue()

    def test_explains_every_step_and_result(self):
        text = self.explain("a@a.ru")
        self.assertIn(f"{len(self.answers):>2}. Этап", text)
        self.assertIn("Уверенность: ", text)
        self.assertIn("Сильные типы: investigative", text)  # one_type, i=1 → второй тип
        self.assertNotIn("Сохранено другое", text)
        first = QuizItem.objects.get(pk=self.answers[0]["a"]).text
        self.assertIn(first, text)

    def test_by_id_and_disabled_item_still_replays(self):
        QuizItem.objects.filter(pk=self.answers[0]["a"]).update(is_active=False)
        self.assertNotIn("ответ пропущен", self.explain(str(self.result.pk)))

    def test_old_result_is_refused(self):
        QuizResult.objects.filter(pk=self.result.pk).update(version=1)
        with self.assertRaises(CommandError):
            self.explain("a@a.ru")
