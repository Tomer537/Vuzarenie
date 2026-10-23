"""Живой фильтр (static/js/live-filter.js): подбор и Вузы обновляются на месте — разметка, фоновые запросы, адрес."""
import pathlib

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
        self.assertIn("js/live-filter.js", html)
        self.assertIn('data-busy="Обновляем программы…"', html)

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


FEED_REGIONS = ["sort-field", "s-areas", "s-city", "sort", "unis"]  # поле сортировки, слова фразы, вкладки, список


class LiveFeedTests(ScoringTestCase):
    """Вузы обновляются на месте тем же live-filter.js: фоновый GET формы или вкладки, подмена data-live, replaceState."""

    def setUp(self):
        self.program(self.a, self.phys, "Физика", SAFE)    # Долгопрудный
        self.program(self.b, self.econ, "Экономика", SAFE)  # Москва
        self.user = User.objects.create_user(email="u@example.com", password="pass12345!")
        self.client.login(email="u@example.com", password="pass12345!")
        self.client.post(reverse("interests_save"), {"areas": ["physics"], "only_areas": "on"})
        from apps.podbor.services import save_user_exams
        from .test_scoring import EXAMS
        save_user_exams(self.user, EXAMS["scores"], 0)  # с баллами есть вкладки сортировки

    def page(self, query="", **headers):
        return self.client.get(reverse("feed") + query, **headers).content.decode()

    def region(self, html, key):
        return re.search(rf'<(\w+)[^>]* data-live="{key}"[^>]*>.*?</\1>', html, re.S).group()

    def test_page_has_live_form_regions_and_script(self):
        html = self.page()
        self.assertIn('<form method="get" action="/feed/" class="unis-form" data-live-form data-live-url="/feed/?sort=score">', html)
        for key in FEED_REGIONS:
            self.assertIn(f'data-live="{key}"', html)
        self.assertIn('<div data-live="sort" data-live-patch>', html)  # вкладки сверяются: фокус на нажатой остаётся
        self.assertIn('data-live-status data-busy="Обновляем вузы…">Найдено 1 вуз</p>', html)
        self.assertIn("js/live-filter.js", html)
        self.assertNotIn("data-autosubmit", html)
        self.assertNotIn("sentence-reopen", pathlib.Path("static/js/sentence.js").read_text())  # без перезагрузки не нужно

    def test_choice_request_gives_new_regions_and_clean_address(self):
        """Город и «Какие вузы показать»: GET с полями формы, как его шлёт fetch (пустые поля тоже) — в ответе новые
        области и чистый адрес для history.replaceState."""
        html = self.page("?sort=alpha&city=%D0%9C%D0%BE%D1%81%D0%BA%D0%B2%D0%B0&mine=0", **FETCH_HEADERS)
        self.assertIn('data-live-url="/feed/?city=%D0%9C%D0%BE%D1%81%D0%BA%D0%B2%D0%B0&amp;mine=0&amp;sort=alpha"', html)
        self.assertIn('<span data-live="s-areas">всем областям</span>', html)
        self.assertIn('<span data-live="s-city">Москве</span>', html)
        self.assertIn('<input type="hidden" name="sort" value="alpha">', self.region(html, "sort-field"))
        unis = self.region(html, "unis")
        self.assertIn("Б университет", unis)
        self.assertNotIn("А университет", unis)  # Долгопрудный отфильтрован
        sort = self.region(html, "sort")
        self.assertIn('href="/feed/?city=%D0%9C%D0%BE%D1%81%D0%BA%D0%B2%D0%B0&amp;mine=0&amp;sort=score" data-live-link>', sort)
        self.assertIn('aria-current="page" data-live-link>По алфавиту</a>', sort)
        # Пустые поля формы в адрес не попадают; по умолчанию — «по вашим областям» и любой город
        default = self.page("?sort=score&city=&mine=1", **FETCH_HEADERS)
        self.assertIn('data-live-url="/feed/?sort=score"', default)
        self.assertIn('<span data-live="s-areas">вашим областям</span>', default)
        self.assertIn("Найдено 1 вуз", default)  # статус для диктора — из ответа

    def test_fetch_and_navigation_give_same_regions(self):
        query = "?city=&mine=0&sort=alpha"
        fetched, navigated = self.page(query, **FETCH_HEADERS), self.page(query, **FORM_HEADERS)
        for key in FEED_REGIONS:
            self.assertEqual(self.region(fetched, key), self.region(navigated, key), key)

    def test_without_js_form_and_links_work(self):
        """Без JS: форма GET с кнопкой «Показать» (с JS её прячет form.is-live), вкладки — обычные ссылки."""
        html = self.page()
        self.assertIn('<button type="submit" class="btn btn--sm unis-form__submit" data-live-submit>Показать</button>', html)
        self.assertIn("form.is-live [data-live-submit] { display: none; }", pathlib.Path("static/css/pages.css").read_text())
        response = self.client.get(reverse("feed"), {"city": "Москва", "mine": "0", "sort": "alpha"})
        self.assertEqual([u.slug for u in response.context["universities"]], ["b"])
        self.assertEqual(response.context["sort"], "alpha")

    def test_script_keeps_history_and_handles_get(self):
        js = pathlib.Path("static/js/live-filter.js").read_text()
        self.assertIn("history.replaceState", js)
        self.assertNotIn("pushState", js)  # «Назад» — на предыдущую страницу, не по шагам фильтра
        self.assertIn("form.method.toLowerCase() === 'get'", js)
        self.assertIn("a[data-live-link]", js)
        self.assertIn("live:updated", pathlib.Path("static/js/feed-search.js").read_text())  # поиск пересобирает список

    def test_update_in_place_dims_and_pages_cross_fade(self):
        """design/motion, этап 3: пока идёт запрос, области бледнеют до 0.5 (aria-busy), новые встают бледными и светлеют;
        переход между страницами — прозрачностью за --dur-ui, шапка своим слоем без анимации, при «уменьшить движение» — нет."""
        pages = pathlib.Path("static/css/pages.css").read_text()
        self.assertIn('[data-exams-refresh][aria-busy="true"] { opacity: .5; }', pages)
        self.assertIn("[data-exams-refresh] { transition: opacity var(--dur-ui) var(--ease-ui-open); }", pages)
        for path in ("static/js/live-filter.js", "static/js/exams-autosave.js"):
            js = pathlib.Path(path).read_text()
            self.assertIn("node.setAttribute('aria-busy', 'true');", js, path)  # новое встаёт бледным, без провала в ноль
            self.assertIn("pagehide", js, path)  # «назад» из bfcache — не бледной
        layers = pathlib.Path("static/css/layers.css").read_text()
        self.assertIn("@media (prefers-reduced-motion: no-preference) {\n  @view-transition { navigation: auto; }\n}", layers)
        self.assertIn(".site-header { view-transition-name: site-header; }", layers)
        self.assertIn("::view-transition-old(site-header) { display: none; }", layers)


class FocusRuleTests(ScoringTestCase):
    """Общее правило: скрипт ставит фокус только после действия с клавиатуры (input-mode.js, window.navKeyboard)."""

    # Вызовы focus() без проверки navKeyboard — только в обработчиках клавиш или там, где так ведёт себя сам браузер
    ALLOWED = {
        ("feed-search.js", "input.focus();"),                     # клавиша «/»
        ("tabs.js", "if (focus) tabs[index].focus();"),           # стрелки во вкладках
        ("select.js", "button.focus(); });"),                     # клик по подписи — как <label> у родного <select>
        ("select.js", "if (focus) button.focus();"),              # выбор в своём списке — фокус на своём поле
        ("unis-filter.js", "search.focus();"),                    # модальное окно: фокус внутрь (showModal и так)
        ("nav.js", "last.focus();"), ("nav.js", "first.focus();"),  # Tab по кругу внутри меню
        ("sentence.js", "?.focus({ preventScroll: true });"),     # focusChoice — его вызов проверяет navKeyboard
        ("sentence.js", "open.focus();"),                         # Esc — фокус на слово фразы
    }

    def test_focus_only_after_keyboard(self):
        found = set()
        for path in pathlib.Path("static/js").glob("*.js"):
            for line in path.read_text().splitlines():
                if ".focus(" in line and "navKeyboard" not in line and not line.strip().startswith("//"):
                    found.add(path.name)
                    self.assertTrue(any(name == path.name and code in line for name, code in self.ALLOWED),
                                    f"{path.name}: {line.strip()}")
        self.assertIn("window.navKeyboard?.()) focusChoice", pathlib.Path("static/js/sentence.js").read_text())
        self.assertIn("js/input-mode.js", self.client.get(reverse("feed")).content.decode())

    def test_choice_focus_ring_only_focus_visible(self):
        css = "".join(p.read_text() for p in pathlib.Path("static/css").glob("*.css"))
        self.assertIn(".cloud label:has(input:focus-visible) {", css)
        self.assertNotRegex(css, r"\.cloud label:has\(input:focus\)")
