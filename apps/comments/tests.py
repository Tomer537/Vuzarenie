from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import University

from .models import Comment
from .views import LIMIT_MESSAGE, LIMIT_PER_HOUR


class CommentDraftTests(TestCase):
    """Отзыв с ошибкой не теряет текст: страница вуза возвращает его в ту же форму; лимит за час виден до набора."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(email="review@example.com", password="pass12345")
        cls.uni = University.objects.create(name="Вуз", slug="uni", city="Москва")
        cls.other = University.objects.create(name="Другой вуз", slug="other", city="Москва")

    def setUp(self):
        self.client.force_login(self.user)

    def page(self, slug="uni"):
        return self.client.get(reverse("university_detail", args=[slug])).content.decode()

    def post(self, text, **extra):
        return self.client.post(reverse("add_comment", args=["uni"]), {"text": text, **extra})

    def test_short_review_comes_back_into_the_form(self):
        response = self.post("Коротко")
        self.assertRedirects(response, "/university/uni/#reviews", fetch_redirect_response=False)
        html = self.page()
        self.assertIn("Напишите не менее 10 символов.", html)
        self.assertRegex(html, r'<textarea name="text"[^>]*>\s*Коротко</textarea>')
        self.assertNotIn("Коротко</textarea>", self.page())  # один раз
        self.assertFalse(Comment.objects.exists())

    def test_short_reply_comes_back_into_its_reply_form(self):
        root = Comment.objects.create(user=self.user, university=self.uni, text="Хороший вуз, советую.")
        self.post("Да", parent=root.pk)
        html = self.page()
        self.assertIn('<details class="comment__reply" open>', html)
        self.assertIn('aria-label="Ваш ответ">Да</textarea>', html)

    def test_draft_belongs_to_its_university(self):
        self.post("Коротко")
        self.assertNotIn("Коротко</textarea>", self.page("other"))

    def test_limit_is_shown_before_typing(self):
        self.assertNotIn(LIMIT_MESSAGE, self.page())
        for n in range(LIMIT_PER_HOUR):
            Comment.objects.create(user=self.user, university=self.uni, text=f"Отзыв номер {n}, по делу.")
        html = self.page()
        self.assertIn(f'<p class="uni-reviews__message" role="status">{LIMIT_MESSAGE}</p>', html)
        self.assertRegex(html, r'<textarea name="text"[^>]*readonly')
        self.assertIn('<button type="submit" class="btn btn--sm" disabled>Отправить</button>', html)
        # Отправили всё же (страница была открыта раньше) — не сохранили, текст вернулся, сообщение одно
        self.post("Длинный отзыв, который не должен пропасть.")
        html = self.page()
        self.assertEqual(Comment.objects.count(), LIMIT_PER_HOUR)
        self.assertIn("Длинный отзыв, который не должен пропасть.</textarea>", html)
        self.assertEqual(html.count(LIMIT_MESSAGE), 1)
