from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User

from .. import services
from ..models import Question, QuizResult

OLD_SCORES = {"realistic": 10, "investigative": 90}


class QuizRedirectTests(TestCase):
    """Пройденный тест: /test/ ведёт на результат, вопросы — только по ?again=1."""

    fixtures = ["quiz"]

    def login_with_result(self):
        user = User.objects.create_user(email="a@a.ru", password="pass12345!")
        QuizResult.objects.create(user=user, scores=OLD_SCORES)
        self.client.force_login(user)
        return user

    def test_guest_without_result_sees_questions(self):
        response = self.client.get(reverse("quiz"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "quiz/quiz.html")

    def test_guest_with_result_in_session_goes_to_result(self):
        session = self.client.session
        session[services.SESSION_KEY] = OLD_SCORES
        session.save()
        response = self.client.get(reverse("quiz"))
        self.assertRedirects(response, reverse("quiz_result"), fetch_redirect_response=False)

    def test_user_with_result_goes_to_result(self):
        self.login_with_result()
        response = self.client.get(reverse("quiz"))
        self.assertRedirects(response, reverse("quiz_result"), fetch_redirect_response=False)

    def test_user_with_result_can_retake(self):
        self.login_with_result()
        response = self.client.get(reverse("quiz") + "?again=1")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "quiz/quiz.html")

    def test_retake_saves_new_result(self):
        user = self.login_with_result()
        answers = {f"q_{q.id}": "2" for q in Question.objects.filter(is_active=True)}
        response = self.client.post(reverse("quiz") + "?again=1", answers)
        self.assertRedirects(response, reverse("quiz_result"), fetch_redirect_response=False)
        self.assertEqual(user.quiz_results.count(), 2)  # старый результат остаётся в истории
        self.assertNotEqual(user.quiz_results.first().scores, OLD_SCORES)
