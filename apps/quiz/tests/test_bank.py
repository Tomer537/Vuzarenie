from io import StringIO

from django.core.management import call_command
from django.test import TestCase

from .. import config
from ..models import InterestArea, InterestType, QuizItem


class BankFixtureTests(TestCase):
    """Фикстура quiz_items: 8 общих занятий на тип и 6 на область (план адаптивного теста, 4.2)."""

    fixtures = ["quiz", "quiz_items"]

    def test_norm_for_every_type_and_area(self):
        for t in InterestType.objects.all():
            self.assertEqual(QuizItem.objects.filter(interest_type=t).count(), config.TYPE_ITEMS, t.code)
        for a in InterestArea.objects.all():
            self.assertEqual(QuizItem.objects.filter(area=a).count(), config.AREA_ITEMS, a.code)

    def test_texts_are_unique(self):
        texts = list(QuizItem.objects.values_list("text", flat=True))
        self.assertEqual(len(texts), len(set(texts)))

    def test_report_without_shortage(self):
        out = StringIO()
        call_command("quiz_bank_report", stdout=out)
        self.assertIn("Нехватки нет", out.getvalue())
        self.assertIn("Всего активных: 144", out.getvalue())

    def test_report_shows_shortage_of_disabled_items(self):
        ids = list(QuizItem.objects.filter(area__code="law").values_list("id", flat=True)[:2])
        QuizItem.objects.filter(id__in=ids).update(is_active=False)
        out = StringIO()
        call_command("quiz_bank_report", stdout=out)
        self.assertIn("не хватает 2", out.getvalue())
        self.assertIn("Нехватка: Юриспруденция", out.getvalue())
