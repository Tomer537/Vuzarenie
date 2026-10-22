from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

from .. import services
from ..models import InterestArea, InterestType, QuizItem, QuizResult
from ..testing import make_quiz_result, quiz_result_data


class QuizItemTests(TestCase):
    """Занятие относится ровно к одному: к типу или к области (план адаптивного теста, 8.1)."""

    fixtures = ["quiz"]

    def setUp(self):
        self.artistic = InterestType.objects.get(code="artistic")
        self.engineering = InterestArea.objects.get(code="engineering")

    def test_type_code_of_general_item(self):
        item = QuizItem.objects.create(text="Нарисовать афишу концерта", interest_type=self.artistic)
        self.assertEqual(item.type_code, "artistic")

    def test_type_code_of_area_item_comes_from_main_type(self):
        item = QuizItem.objects.create(text="Спаять схему", area=self.engineering)
        self.assertEqual(item.type_code, "realistic")

    def test_both_or_none_is_rejected_by_database(self):
        for kwargs in ({}, {"interest_type": self.artistic, "area": self.engineering}):
            with self.subTest(kwargs=kwargs), self.assertRaises(IntegrityError), transaction.atomic():
                QuizItem.objects.create(text="Занятие", **kwargs)

    def test_new_result_is_version_2(self):
        user = User.objects.create_user(email="a@a.ru", password="pass12345!")
        self.assertEqual(QuizResult.objects.create(user=user, scores={}).version, 2)


class QuizItemAdminTests(TestCase):
    fixtures = ["quiz"]

    def setUp(self):
        admin = User.objects.create_superuser(email="admin@a.ru", password="pass12345!")
        self.client.force_login(admin)

    def test_add_item(self):
        response = self.client.post(reverse("admin:quiz_quizitem_add"), {
            "text": "Спаять схему, которая включает свет по хлопку",
            "area": InterestArea.objects.get(code="engineering").pk,
            "is_active": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(QuizItem.objects.get().area.code, "engineering")

    def test_add_item_with_type_and_area_shows_error(self):
        response = self.client.post(reverse("admin:quiz_quizitem_add"), {
            "text": "Занятие",
            "interest_type": InterestType.objects.get(code="artistic").pk,
            "area": InterestArea.objects.get(code="engineering").pk,
        })
        self.assertContains(response, "Укажите что-то одно")
        self.assertFalse(QuizItem.objects.exists())

    def test_list_filters_by_type_including_areas(self):
        QuizItem.objects.create(text="Собрать полку", interest_type=InterestType.objects.get(code="realistic"))
        QuizItem.objects.create(text="Спаять схему", area=InterestArea.objects.get(code="engineering"))
        QuizItem.objects.create(text="Нарисовать афишу", interest_type=InterestType.objects.get(code="artistic"))
        response = self.client.get(reverse("admin:quiz_quizitem_changelist") + "?type=realistic")
        self.assertContains(response, "Собрать полку")
        self.assertContains(response, "Спаять схему")
        self.assertNotContains(response, "Нарисовать афишу")


class GuestResultOnLoginTests(TestCase):
    """Вход после теста гостем: свежее заменяет прежнее, но неясный результат гостя не ложится поверх ясного."""

    def setUp(self):
        self.user = User.objects.create_user(email="quiz-login@example.com", password="pass12345")

    def login_after_guest_quiz(self, data):
        session = self.client.session
        session[services.RESULT_KEY] = data
        session.save()
        self.client.force_login(self.user)
        return services.latest_result(self.user)

    def test_unclear_guest_keeps_clear_account_result(self):
        make_quiz_result(self.user, ["social"], [])
        latest = self.login_after_guest_quiz(quiz_result_data([], [], "unclear"))
        self.assertEqual((latest.confidence, latest.top_types), ("clear", ["social"]))
        self.assertEqual(self.user.quiz_results.count(), 1)

    def test_clear_guest_replaces_as_before(self):
        make_quiz_result(self.user, ["social"], [])
        latest = self.login_after_guest_quiz(quiz_result_data(["artistic"], [], "mixed"))
        self.assertEqual(latest.top_types, ["artistic"])

    def test_unclear_guest_saved_when_account_has_no_clear_result(self):
        self.assertEqual(self.login_after_guest_quiz(quiz_result_data([], [], "unclear")).confidence, "unclear")
        make_quiz_result(self.user, [], [], "unclear")
        self.assertEqual(self.login_after_guest_quiz(quiz_result_data([], [], "unclear")).confidence, "unclear")
        self.assertEqual(self.user.quiz_results.count(), 3)
