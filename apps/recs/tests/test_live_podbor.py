"""Живой подбор (static/js/live-podbor.js): разметка страницы и фоновая отправка формы."""
import re

from django.test import Client
from django.urls import reverse

from apps.accounts.models import User

from .test_scoring import SAFE, ScoringTestCase

LIVE_REGIONS = ["s-areas", "s-city", "reset", "fee-errors", "results"]  # тексты кнопок фразы, сброс, ошибки, результаты
# Заголовки, которые Firefox ставит у fetch(): не переход по странице, а фоновый запрос
FETCH_HEADERS = {
    "HTTP_ACCEPT": "*/*",
    "HTTP_SEC_FETCH_MODE": "cors",
    "HTTP_SEC_FETCH_DEST": "empty",
    "HTTP_SEC_FETCH_SITE": "same-origin",
    "HTTP_ORIGIN": "http://testserver",
}
FORM_HEADERS = {
    "HTTP_ACCEPT": "text/html,application/xhtml+xml",
    "HTTP_SEC_FETCH_MODE": "navigate",
    "HTTP_SEC_FETCH_DEST": "document",
}


def regions(html):
    """HTML областей data-live без CSRF-токенов (маска токена разная при каждой отрисовке)."""
    html = re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', "", html)
    return {key: re.search(rf'data-live="{key}".*?(?=data-live=|$)', html, re.S).group() for key in LIVE_REGIONS}


class LivePodborTests(ScoringTestCase):
    def setUp(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.program(self.b, self.design, "Дизайн")
        User.objects.create_user(email="u@example.com", password="pass12345!")

    def client_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.login(email="u@example.com", password="pass12345!")
        client.get(reverse("podbor"))
        return client, client.cookies["csrftoken"].value

    def test_page_has_live_regions_and_button_without_js(self):
        html = self.client.get(reverse("podbor")).content.decode()
        for key in LIVE_REGIONS:
            self.assertIn(f'data-live="{key}"', html)
        self.assertIn("data-live-form", html)
        self.assertIn('data-live-status', html)
        self.assertRegex(html, r'<button type="submit" class="btn btn--sm" data-live-submit>Показать программы</button>')
        self.assertIn("js/live-podbor.js", html)
        self.assertNotIn("js/live-podbor.js", self.client.get(reverse("feed")).content.decode())

    def test_fetch_post_same_as_form_post(self):
        data = {"areas": ["physics", "economics"], "only_areas": "on", "city": "", "place": "any", "max_fee": ""}
        pages = {}
        for name, headers in [("fetch", FETCH_HEADERS), ("form", FORM_HEADERS)]:
            client, token = self.client_with_csrf()
            response = client.post(reverse("interests_save"), {**data, "csrfmiddlewaretoken": token},
                                   follow=True, **headers)
            self.assertEqual(response.status_code, 200)
            pages[name] = response
        fetch, form = pages["fetch"], pages["form"]
        self.assertEqual(fetch.redirect_chain, form.redirect_chain)  # тот же /podbor/?… для history
        self.assertEqual(fetch.context["result"]["total"], 2)
        self.assertEqual(regions(fetch.content.decode()), regions(form.content.decode()))
        self.assertIn('data-total="2"', fetch.content.decode())

    def test_fetch_without_csrf_rejected(self):
        client, _ = self.client_with_csrf()
        response = client.post(reverse("interests_save"), {"areas": ["physics"]}, **FETCH_HEADERS)
        self.assertEqual(response.status_code, 403)
