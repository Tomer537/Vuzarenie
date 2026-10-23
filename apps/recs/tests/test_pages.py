"""Лента «Вузы», стартовая главная и инструкция. Номера сценариев — из плана, 12.1."""
import pathlib
import re

from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import Direction, Program, University
from apps.podbor.models import SavedProgram
from apps.podbor.services import save_user_exams
from apps.recs.store import UserStore

from apps.scores.models import ProgramSubject

from . import markup

from .test_scoring import DREAM, EXAMS, LOW, REAL, SAFE, ScoringTestCase


class PagesTestCase(ScoringTestCase):
    def login(self, interests=None):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        for code, (state, source) in (interests or {}).items():
            UserStore(user).set(code, state, source)
        self.client.force_login(user)
        return user

    def slugs(self, universities):
        return [u.slug for u in universities]

    def lead_types(self):
        """Ведущие типы профиля текущего посетителя (подсветка плиток гайда)."""
        from apps.recs.profile import get_profile
        return get_profile(self.client.get(reverse("home")).wsgi_request).lead_types

    def types_line(self, html):
        """Сильные типы в абзаце профиля: [(код типа, имя)] — залитые .fill.is-on."""
        start = html.index('<p class="comp prof__types">')
        return re.findall(r'<span class="fill is-on c--(\w+)">([^<]*)</span>', html[start:html.index("</p>", start)])

    def flash_lit(self, html):
        """Горящие лучи вспышки профиля (data-lit) или "" — серая."""
        flash = re.search(r'<svg class="flash prof__flash"[^>]*>', html).group(0)
        lit = re.search(r'data-lit="([^"]*)"', flash)
        return lit.group(1) if lit else ""


class FeedTests(PagesTestCase):
    """Вузы (docs/redesign-v5/PROMPT.md, 6.6): фраза-фильтр, фильтр «по вашим областям», город, сортировка, строки."""

    def feed(self, query=""):
        return self.client.get(reverse("feed") + query)

    def sentence(self, response):
        html = response.content.decode()
        start = html.index('<p class="sentence')
        return re.sub(r"<[^>]+>", "", html[start:html.index("</p>", start)])

    def rows(self, response):
        """Строки фразы по разметке: [[части строки], …] (.sentence__row > .sentence__seg), без тегов."""
        html = response.content.decode()
        start = html.index('<p class="sentence')
        sentence = html[start:html.index("</p>", start)]
        return [[re.sub(r"<[^>]+>", "", seg) for seg in re.findall(r'<span class="sentence__seg">(.*?)</span>(?=</span>| <span)', row)]
                for row in re.split(r'<span class="sentence__row">', sentence)[1:]]

    def test_search_without_js(self):
        """?q= без JS: сервер прячет неподошедшие строки (hidden data-search-miss) и пишет «Найдено N вузов»;
        с JS их возвращает feed-search.js. q уходит с фильтрами и в ссылках сортировки, город — из формы в шапке."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        line = lambda html, slug: re.search(rf'<div class="prog"[^>]*>(?:(?!<div class="prog").)*?/university/{slug}/', html, re.S).group(0)
        html = self.feed("?q=МОСКВ").content.decode()  # город, без регистра
        self.assertNotIn("data-search-miss", line(html, "b"))
        self.assertIn(" hidden data-search-miss>", line(html, "a"))
        self.assertIn('data-search-count role="status" aria-live="polite">Найдено 1 вуз</p>', html)
        self.assertIn('<input type="hidden" name="q" value="МОСКВ">', html)  # фильтры не теряют поиск
        self.assertIn('class="results__empty" data-search-empty hidden>', html)
        none = self.feed("?q=zzzz").content.decode()
        self.assertIn('class="results__empty" data-search-empty>', none)  # «Вузы не найдены»
        self.assertIn('data-search-count role="status" aria-live="polite" hidden></p>', none)
        plain = self.feed().content.decode()
        self.assertNotIn("data-search-miss", plain)
        self.assertIn('data-search-count role="status" aria-live="polite" hidden></p>', plain)
        # Название и сокращение, «ё» как «е»
        self.a.short_name = "ЁЛКА"
        self.a.save()
        self.assertNotIn("data-search-miss", line(self.feed("?q=елка университет").content.decode(), "a"))
        # Вошедший с баллами: сортировка ссылками несёт q; поиск в шапке на этой странице несёт город и сортировку
        self.login({"physics": ("on", "manual")})
        save_user_exams(User.objects.get(email="u@example.com"), EXAMS["scores"], 0)
        html = self.feed("?city=Москва&q=б").content.decode()
        self.assertIn('href="/feed/?city=%D0%9C%D0%BE%D1%81%D0%BA%D0%B2%D0%B0&amp;sort=alpha&amp;q=%D0%B1"', html)
        header = html[html.index("data-site-search"):html.index("</form>", html.index("data-site-search"))]
        self.assertIn('<input type="hidden" name="city" value="Москва">', header)
        self.assertIn('<input type="hidden" name="sort" value="score">', header)
        other = self.client.get(reverse("podbor")).content.decode()
        other_header = other[other.index("data-site-search"):other.index("</form>", other.index("data-site-search"))]
        self.assertNotIn('type="hidden"', other_header)  # на других страницах поиск открывает Вузы как есть

    def test_guest_alphabet_without_tabs(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE - 10)
        self.program(self.b, self.econ, "Экономика без данных")
        response = self.feed()
        self.assertEqual((response.context["sort"], response.context["sortable"]), ("alpha", False))
        self.assertNotContains(response, 'aria-label="Сортировка"')  # без баллов вкладок нет
        self.assertEqual(self.slugs(response.context["universities"]), ["a", "b"])  # по алфавиту
        self.assertEqual(self.sentence(response), "Вузы по всем областям в любом городе")  # областей нет — выбирать нечего
        self.assertNotContains(response, 'aria-controls="panel-mine"')  # «всем областям» — простой текст, без панели
        self.assertNotContains(response, 'id="panel-mine"')
        html = response.content.decode()
        self.assertIn('<p class="pmeta">Москва · 2 программы</p>', html)
        self.assertRegex(html, r"<b>130</b>\s*<span>самый низкий проходной</span>")
        self.assertIn('data-search=" Б университет Москва" data-short="" data-name="Б университет" data-city="Москва"', html)
        for gone in ("uni-card", 'class="card__tags"', 'class="bars"', 'class="like', "Пройдите тест", "featured"):
            self.assertNotIn(gone, html)

    def test_areas_filter_and_toggle(self):
        design_uni = University.objects.create(name="В дизайна", slug="design", city="Москва")
        self.program(design_uni, self.design, "Дизайн", SAFE)
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.econ, "Экономика", SAFE - 20)
        self.program(self.b, self.econ, "Экономика")
        self.login({"design": ("off", "manual"), "physics": ("on", "manual")})
        mine = self.feed()
        self.assertTrue(mine.context["mine"])
        self.assertEqual(self.slugs(mine.context["universities"]), ["a"])  # только с программами по моим областям
        self.assertEqual(self.sentence(mine), "Вузы по вашим областям в любом городе")
        html = mine.content.decode()
        self.assertIn('<p class="pmeta">Долгопрудный · 2 программы, <b>1</b> в ваших областях</p>', html)
        self.assertRegex(html, r"<b>140</b>\s*<span>самый низкий проходной в ваших областях</span>")  # не 120 экономики
        everything = self.feed("?mine=0")
        self.assertFalse(everything.context["mine"])
        self.assertEqual(set(self.slugs(everything.context["universities"])), {"a", "b", "design"})  # и «не моё» тоже
        self.assertEqual(self.sentence(everything), "Вузы по всем областям в любом городе")
        self.assertContains(everything, 'name="mine" value="0" checked')
        # «Какие вузы показать» — абзац вариантов, оба со строчной, как продолжение фразы
        self.assertContains(everything, 'value="1">по вашим областям</label>,</span> <span class="item">')
        self.assertContains(everything, 'value="0" checked>по всем областям</label></span></p>')

    def test_city_filter(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        moscow = self.feed("?city=Москва")
        self.assertEqual(self.slugs(moscow.context["universities"]), ["b"])
        self.assertEqual(self.sentence(moscow), "Вузы по всем областям в Москве")
        # Город — список вариантов в панели (радиокнопки, без <select>), выбранный отмечен checked
        self.assertContains(moscow, '<label class="fill"><input type="radio" class="visually-hidden" '
                                    'name="city" value="Москва" checked>Москва</label>')
        self.assertNotContains(moscow, '<select name="city"')
        self.assertEqual(self.slugs(self.feed("?city=Атлантида").context["universities"]), ["a", "b"])  # нет в базе — любой
        # Город, где вузы есть, а программ нет, в списке не показываем и как фильтр не принимаем
        University.objects.create(name="Пустой", slug="empty", city="Нижний Новгород")
        response = self.feed("?city=Нижний Новгород")
        self.assertEqual(response.context["city"], "")
        self.assertEqual([v for v, _ in response.context["city_options"]], ["", "Долгопрудный", "Москва"])
        self.assertNotContains(response, 'value="Нижний Новгород"')
        # Без JS форма GET отправляет city — список вузов отбирается по нему
        self.assertContains(self.feed(), '<form method="get" action="/feed/" class="unis-form" data-live-form data-live-url="/feed/">')
        self.assertContains(self.feed(), 'name="city" value="" checked>Любой город</label>,</span> <span class="item">')

    def test_sentence_rows_same_as_podbor(self):
        """Фраза — та же форма, что в подборе: две строки с переносом перед «в» при любом выборе, на телефоне каждая
        часть своей строкой (три .sentence__seg) — фраза не скачет при переключении областей."""
        self.program(self.a, self.phys, "Физика", SAFE)
        guest = self.feed()
        self.login({"physics": ("on", "manual")})
        variants = {
            "guest": guest,
            "mine": self.feed(),
            "all": self.feed("?mine=0"),
            "city": self.feed("?mine=0&city=Долгопрудный"),
        }
        for name, response in variants.items():
            with self.subTest(name):
                self.assertContains(response, '<p class="sentence sentence--rows">')
                rows = self.rows(response)
                self.assertEqual([len(row) for row in rows], [2, 1])  # «Вузы» «по …» / «в …»
                self.assertEqual(rows[0][0], "Вузы")
                self.assertRegex(rows[0][1], r"^по (вашим|всем) областям$")
                self.assertTrue(rows[1][0].startswith("в "))
        self.assertEqual(self.rows(variants["mine"])[0][1], "по вашим областям")
        self.assertEqual(self.rows(variants["all"])[0][1], "по всем областям")
        # Слово областей раскрывает панель «Какие вузы показать»
        self.assertContains(variants["mine"], '<button type="button" aria-expanded="false" aria-controls="panel-mine" '
                                              'data-sentence-toggle><span data-live="s-areas">вашим областям</span></button>')

    def test_choices_paragraph_wraps_between_options(self):
        """Абзац вариантов переносится по ширине колонки: между вариантами — пробел снаружи неразрывного .item
        (было: «, » внутри .item без пробела между ними — абзац из 6 городов уходил за правый край)."""
        cities = ["Екатеринбург", "Казань", "Нижний Новгород", "Ростов-на-Дону", "Санкт-Петербург", "Новосибирск"]
        for i, city in enumerate(cities):
            self.program(University.objects.create(name=f"Вуз {i}", slug=f"u{i}", city=city), self.phys, f"Физика {i}")
        html = self.feed().content.decode()
        start = html.index('<p class="cloud" data-choices>', html.index('id="panel-city"'))
        paragraph = html[start:html.index("</p>", start)]
        items = re.findall(r'<span class="item">.*?</span>', paragraph)
        self.assertEqual(len(items), 7)  # «Любой город» и шесть городов с программами
        self.assertEqual(paragraph.count('</span> <span class="item">'), len(items) - 1)  # перенос возможен после каждого
        self.assertIn('>Ростов-на-Дону</label>,</span>', paragraph)  # запятая — с вариантом, не переносится отдельно
        css = pathlib.Path("static/css/pages.css").read_text()
        self.assertIn(".cloud[data-choices] .item { white-space: nowrap; }", css)  # и на телефоне вариант целиком

    def test_sort_by_scores_then_lowest_passing(self):
        c = University.objects.create(name="В университет", slug="c", city="Томск")
        self.program(self.a, self.phys, "Физика А1", SAFE)
        self.program(self.a, self.phys, "Физика А2", SAFE)  # 2 программы, где баллов хватает
        self.program(self.b, self.phys, "Физика Б", REAL)   # 1, самый низкий проходной 155
        self.program(c, self.phys, "Физика В", SAFE)        # 1, самый низкий проходной 140
        self.program(c, self.phys, "Физика В мечта", DREAM)
        user = self.login({"physics": ("on", "manual")})
        save_user_exams(user, EXAMS["scores"], 0)
        response = self.feed()
        self.assertEqual((response.context["sort"], response.context["sortable"]), ("score", True))
        self.assertEqual(self.slugs(response.context["universities"]), ["a", "c", "b"])
        self.assertContains(response, '<a href="/feed/?sort=score" aria-current="page" data-live-link>По вашим баллам</a>')
        self.assertContains(response, '<a href="/feed/?sort=alpha" data-live-link>По алфавиту</a>')
        alpha = self.feed("?sort=alpha")
        self.assertEqual(self.slugs(alpha.context["universities"]), ["a", "b", "c"])
        self.assertContains(alpha, '<a href="/feed/?sort=alpha" aria-current="page" data-live-link>По алфавиту</a>')
        self.assertContains(self.feed("?city=Томск&sort=alpha"), 'href="/feed/?city=%D0%A2%D0%BE%D0%BC%D1%81%D0%BA&amp;sort=score"')

    def test_empty_universities_last_and_no_zero_areas_tail(self):
        University.objects.create(name="А пустой", slug="empty", city="Владивосток")  # по алфавиту первый
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        user = self.login({"physics": ("on", "manual")})
        save_user_exams(user, EXAMS["scores"], 0)
        for sort in ("score", "alpha"):
            response = self.feed(f"?mine=0&sort={sort}")
            self.assertEqual(self.slugs(response.context["universities"])[-1], "empty", sort)
        html = response.content.decode()
        self.assertIn('<p class="pmeta">Владивосток · программ пока нет</p>', html)  # та же фраза, что у вуза; без «, 0 в ваших областях»
        uni = self.client.get(reverse("university_detail", args=["empty"])).content.decode()
        self.assertIn('<p class="comp uni-sum">Программ пока нет.</p>', uni)
        self.assertIn('<p class="uni-empty">Программ пока нет.</p>', uni)
        self.assertNotIn("не внесены", uni)
        self.assertIn('<p class="pmeta">Москва · 1 программа</p>', html)  # программы есть, но не в ваших областях
        self.assertIn('<p class="pmeta">Долгопрудный · 1 программа, <b>1</b> в ваших областях</p>', html)

    def test_more_button(self):
        for n in range(11):
            uni = University.objects.create(name=f"Вуз {n:02}", slug=f"u{n}", city="Томск")
            self.program(uni, self.phys, "Физика", SAFE)
        html = self.feed().content.decode()
        self.assertIn('<button type="button" class="btn btn--ghost btn--sm" data-more-btn></button>', html)
        self.assertEqual(html.count(" data-extra"), 4)  # 13 вузов: видно 9

    def test_20_no_query_per_program(self):
        """Число запросов ленты не зависит от числа программ и вузов.

        Предел 19 у вошедшего: сессия и пользователь (2); профиль — тест, баллы, области, типы,
        «Мой список», лайки, программы лайкнутых вузов, интересы, предпочтения (9); все программы
        с проходными, предметами и их названиями (4); вузы со счётчиками (1); города для фильтра (1);
        уровни программ и вузов (2: проходные и предметы всех программ). Числа строк вузов (программ в ваших
        областях, самый низкий проходной) считаются из тех же оценённых программ — без запроса на вуз.
        Тест и области страница берёт из профиля, второй раз не читает.
        """
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика")
        user = self.login({"physics": ("on", "manual")})
        SavedProgram.objects.create(user=user, program=program)
        Favorite.objects.create(user=user, university=self.b)
        with self.assertNumQueries(19):
            self.client.get(reverse("feed"))

        for n in range(10):
            uni = University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск")
            for k in range(5):
                self.program(uni, self.design, f"Дизайн {k}", SAFE + k)
        with self.assertNumQueries(19):
            self.client.get(reverse("feed"))


class HomeStartTests(PagesTestCase):
    """Главная (docs/redesign-v5/PROMPT.md, 6.2): заголовок со вспышкой, абзац, области абзацем с отметкой
    сохранённых интересов (у гостя тоже), итог и кнопки; форма уходит в подбор."""

    def setUp(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.econ, "Экономика 1")
        self.program(self.b, self.econ, "Экономика 2")

    def checked(self, html):
        return re.findall(r'name="areas" value="(\w+)"[^>]*checked', html)

    def test_pick_is_saved_as_my_areas(self):
        """Выбор на главной сохраняется «Моими областями» тем же путём, что фильтры подбора (interests_save), — и гостю,
        и вошедшему; город, места и цену главная не шлёт, они не меняются."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        for who in ("guest", "user"):
            if who == "user":
                self.login()
            podbor = reverse("podbor")
            self.client.post(reverse("interests_save"), {"areas": ["physics"], "only_areas": "on", "city": "Москва", "place": "budget"})
            response = self.client.post(reverse("interests_save"), {"areas": ["economics"], "only_areas": "on"})
            self.assertRedirects(response, podbor + "?areas=economics&only_areas=on", fetch_redirect_response=False)
            self.assertEqual(self.checked(self.client.get(reverse("home")).content.decode()), ["economics"], who)
            plain = self.client.get(podbor)  # «Подбор» в шапке: те же области, город и места — прежние
            self.assertEqual(plain.context["selected_areas"], ["economics"], who)
            self.assertEqual(plain.context["sentence_city"], "Москве", who)
            self.assertEqual(plain.context["form"].initial["place"], "budget", who)
            self.client.post(reverse("interests_save"), {"only_areas": "on"})  # «Показать все программы»
            self.assertEqual(self.checked(self.client.get(reverse("home")).content.decode()), [], who)

    def test_new_guest_has_hero_areas_and_form(self):
        response = self.client.get(reverse("home"))
        html = response.content.decode()
        self.assertContains(response, '<p class="label">Подбор вузов по баллам и интересам</p>')
        self.assertContains(response, 'class="display" id="home-title">Поймите, кем хотите стать<svg class="flash" data-flash')
        self.assertContains(response, '<p class="comp comp--home lightup">Отметьте, что вам интересно, и введите баллы ЕГЭ. '
                                      '<span class="g">Мы разложим программы на надёжные, реальные и мечту.</span></p>')
        self.assertContains(response, f'method="post" action="{reverse("interests_save")}"')
        self.assertContains(response, '<input type="hidden" name="only_areas" value="on">')
        # Области с программами, в порядке базы (физика раньше экономики), цвет типа у каждой, ничего не отмечено
        self.assertEqual([a["code"] for a in response.context["areas"]], ["physics", "economics"])
        self.assertIn('<label class="fill c--investigative"><input type="checkbox" class="visually-hidden" name="areas" '
                      'value="physics" data-type="investigative" data-count="1">Физика и энергетика</label>, ', html)
        self.assertEqual(self.checked(html), [])
        self.assertContains(response, "Нажмите на то, что интересно")
        self.assertContains(response, ">Показать все программы</button>")
        self.assertContains(response, f'href="{reverse("quiz")}" class="btn btn--ghost">Не знаю, пройти тест')
        hero = html[html.index('<h1 class="display"'):html.index("</h1>")]
        self.assertNotIn("data-lit=", hero)  # вспышка заголовка серая: лучей нет
        self.assertNotContains(response, 'class="figures')  # слоя фигур нет
        self.assertNotContains(response, "js/story.js")

    def test_guest_saved_interests_are_marked(self):
        session = self.client.session
        session["recs_interests"] = {"physics": {"state": "on", "source": "manual"}}
        session.save()
        response = self.client.get(reverse("home"))
        self.assertEqual(self.checked(response.content.decode()), ["physics"])  # свой выбор гостя, не пример
        self.assertContains(response, "Выбрано <b>1</b> область · <b>1</b> программа")
        self.assertContains(response, ">Показать 1 программу</button>")
        self.assertContains(response, 'data-lit="investigative"')  # луч типа отмеченной области

    def test_account_interests_are_marked_and_counted(self):
        self.login({"economics": ("on", "manual"), "physics": ("off", "manual")})
        response = self.client.get(reverse("home"))
        self.assertEqual(self.checked(response.content.decode()), ["economics"])  # «не моё» не отмечено
        self.assertEqual((response.context["marked_count"], response.context["marked_programs"]), (1, 2))
        self.assertContains(response, "Выбрано <b>1</b> область · <b>2</b> программы")
        self.assertContains(response, ">Показать 2 программы</button>")
        self.assertContains(response, 'data-lit="conventional"')

    def test_empty_account_starts_without_marks(self):
        self.login()
        response = self.client.get(reverse("home"))
        self.assertEqual(self.checked(response.content.decode()), [])
        self.assertContains(response, ">Показать все программы</button>")

    def test_quiz_result_link_instead_of_quiz(self):
        from apps.quiz.testing import make_quiz_result

        user = self.login()
        make_quiz_result(user, ["investigative"], ["physics"])
        response = self.client.get(reverse("home"))
        self.assertTrue(response.context["has_quiz"])
        self.assertContains(response, f'href="{reverse("quiz_result")}" class="btn btn--ghost">Мой результат')
        self.assertNotContains(response, "Не знаю, пройти тест")

    def test_form_targets_work_in_podbor(self):
        """Форма главной: несколько областей из адреса — временный фильтр; без областей — все программы."""
        self.login({"physics": ("on", "manual")})
        podbor = self.client.get(reverse("podbor") + "?areas=physics&areas=economics&only_areas=on")
        self.assertEqual(podbor.context["selected_areas"], ["physics", "economics"])
        everything = self.client.get(reverse("podbor") + "?only_areas=on")
        self.assertEqual(everything.context["selected_areas"], [])  # не сохранённая физика, а все области
        self.assertEqual(self.client.get(reverse("podbor")).context["selected_areas"], ["physics"])  # интересы целы

    def test_guide_is_public_and_keeps_original_steps_and_scripts(self):
        response = self.client.get(reverse("guide"))
        self.assertTemplateUsed(response, "guide.html")
        for step in ("points", "interests", "list", "unis", "saved"):
            self.assertContains(response, f'id="step-{step}"')
        self.assertNotContains(response, "js/story.js")  # маршрута на фоне больше нет
        self.assertNotContains(response, "js/pick-light.js")  # света от точки больше нет
        self.assertContains(response, 'href="/guide/" aria-current="page">Как это работает')  # ссылка в подвале

    def test_home_query_count_does_not_grow_with_catalog(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as initial:
            self.client.get(reverse("home"))
        for n in range(12):
            self.program(self.a, self.phys, f"Физика {n}", SAFE)
        with CaptureQueriesContext(connection) as populated:
            self.client.get(reverse("home"))
        self.assertEqual(len(initial), len(populated))


class GuideTests(PagesTestCase):
    def test_no_summary_without_exams(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        context = self.client.get(reverse("guide")).context
        self.assertIsNone(context["summary"])
        self.assertFalse(context["has_exams"])

    def test_summary_counts_and_top_from_different_universities(self):
        self.program(self.a, self.phys, "Физика А", SAFE)
        self.program(self.a, self.econ, "Экономика А", SAFE)
        self.program(self.b, self.phys, "Физика Б", SAFE)
        user = self.login({"physics": ("on", "manual")})
        save_user_exams(user, EXAMS["scores"], EXAMS.get("bonus", 0))
        context_response = self.client.get(reverse("guide"))
        context = context_response.context
        summary = context["summary"]
        self.assertIsNotNone(summary)
        self.assertGreaterEqual(summary["counts"]["total"], 1)
        self.assertEqual(summary["counts"]["total"], sum(summary["counts"][g] for g in ("safe", "real", "dream")))
        universities = [i["university"].id for i in summary["top"]]
        self.assertEqual(len(universities), len(set(universities)))  # три лучших — из разных вузов
        self.assertLessEqual(len(summary["top"]), 3)
        # Программа ведёт на свою строку во вкладке «Программы», а не просто на страницу вуза
        html = context_response.content.decode()
        for item in summary["top"]:
            self.assertIn(f'{reverse("university_detail", args=[item["university"].slug])}#program-{item["program"].id}', html)

    def test_type_tiles_count_programs_and_link_to_podbor(self):
        for n in range(3):
            self.program(self.a, self.econ, f"Экономика {n}")
        self.program(self.a, self.phys, "Физика")
        tiles = {t["code"]: t for t in self.client.get(reverse("guide")).context["type_tiles"]}
        self.assertEqual(set(tiles), {"conventional", "investigative"})  # только типы, у которых есть программы
        self.assertEqual(tiles["conventional"]["programs_count"], 3)
        self.assertEqual(tiles["investigative"]["programs_count"], 1)
        self.assertIn("areas=economics", tiles["conventional"]["url"])
        self.assertIn("only_areas=on", tiles["conventional"]["url"])
        self.assertNotIn("svg", tiles["conventional"])  # фигур у типов больше нет

    def test_no_database_numbers_strip(self):
        """Полосы «N программ в базе · N вузов · N областей» больше нет (этап 2 design/anti-template)."""
        self.program(self.a, self.phys, "Физика")
        response = self.client.get(reverse("guide"))
        self.assertNotIn("stats", response.context)
        self.assertNotContains(response, "в базе")
        self.assertNotContains(response, 'aria-label="Что в базе"')


class LeadTypesTests(PagesTestCase):
    """Ведущие типы профиля: все типы с отмеченными областями, без ограничения по количеству."""

    # Пять «Моих интересов» пяти разных типов, веса по убыванию
    FIVE = {
        "physics": ("on", "manual"),      # investigative 1.0
        "engineering": ("on", "manual"),  # realistic 1.0 (IT с этапа 12 — исследователь)
        "economics": ("on", "quiz"),      # conventional 0.7
        "law": ("on", "quiz"),            # enterprising 0.7
        "design": ("off", "manual"),      # artistic — исключена, не считается
    }

    def test_lead_types_all_checked_types_by_weight_then_site_order(self):
        # Без теста: по весу (manual 1.0, quiz 0.7), при равенстве — порядок типов на сайте, не код
        p = self.profile(interests={**self.FIVE, "history": ("on", "quiz")})
        self.assertEqual(p.lead_types, ["realistic", "investigative", "social", "enterprising", "conventional"])
        self.assertEqual(self.profile().lead_types, [])

    def test_lead_types_with_quiz_by_test_percent(self):
        from apps.recs.tests.test_scoring import quiz_result

        result = quiz_result(["conventional"], ["economics"])
        result.scores = {"realistic": 40, "investigative": 70, "artistic": 10, "social": 90,
                         "enterprising": 55, "conventional": 80}
        p = self.profile(interests=self.FIVE, quiz=result)
        # Социальный — 90%, но его областей не отмечено: не ведущий
        self.assertEqual(p.lead_types, ["conventional", "investigative", "enterprising", "realistic"])

    def test_guide_tiles_marked_from_lead_types(self):
        engineering = Direction.objects.create(code="15.03.01", name="Машиностроение")
        for direction, name in [(self.phys, "Физика"), (engineering, "Машиностроение"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        law = Direction.objects.create(code="40.03.01", name="Юриспруденция")
        self.program(self.b, law, "Право")
        self.program(self.b, self.design, "Дизайн Б")
        self.login(self.FIVE)

        home = self.client.get(reverse("guide"))
        marked = {t["code"]: t["marked"] for t in home.context["type_tiles"]}
        # Плитка «ваш тип» — у четырёх типов выбранных областей; дизайн (творец) не выбран
        self.assertEqual(marked, {"investigative": True, "realistic": True, "conventional": True,
                                  "enterprising": True, "artistic": False})
        html = home.content.decode()
        self.assertEqual(html.count("выбран вами"), 4)
        self.assertEqual(html.count("guide-type c--"), 5)

    def test_guest_without_interests_tiles_without_mark(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        home = self.client.get(reverse("guide"))
        html = home.content.decode()
        self.assertTrue(home.context["type_tiles"])
        # Выбранных нет — ни одной плитки с отметкой «ваш тип», а цвет типа у всех
        self.assertEqual({t["marked"] for t in home.context["type_tiles"]}, {False})
        self.assertNotIn("выбран вами", html)
        self.assertNotIn("is-chosen", html)


class ScreenColorsTests(PagesTestCase):
    """Типы на экране профиля (PROMPT 6.8): сильные типы теста — словами с заливкой и лучами вспышки, независимо
    от отмеченных областей; ведущие типы (по областям) красят только плитки гайда. Полос, витрины и слоя фигур
    нет ни на одной странице (редизайн v5, раздел 5)."""

    def test_profile_types_from_test_without_marks(self):
        from apps.quiz.testing import make_quiz_result
        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login()  # без отметок
        make_quiz_result(user, ["realistic"], [])  # тест есть, а отмеченных областей нет — ведущих типов нет
        self.assertEqual(self.lead_types(), [])
        self.assertNotContains(self.client.get(reverse("feed")), 'class="bar')  # полос нет нигде
        profile = self.client.get(reverse("profile")).content.decode()
        self.assertEqual(self.types_line(profile), [("realistic", "Практик")])
        self.assertEqual(self.flash_lit(profile), "realistic")
        self.assertNotIn('class="bar', profile)

    def test_manual_interests_without_quiz_keep_quiz_link(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("guide"))
        self.assertNotIn("figure_areas", response.context)  # фигур больше нет
        self.assertFalse(response.context["has_quiz"])
        self.assertContains(response, "Пройти тест")  # но тест всё ещё предлагается

    def test_profile_types_from_test_not_from_areas_and_no_figures(self):
        from apps.quiz.testing import make_quiz_result

        for direction, name in [(self.phys, "Физика"), (self.cs, "IT"), (self.econ, "Экономика"),
                                (self.design, "Дизайн")]:
            self.program(self.a, direction, name, SAFE)
        user = self.login(LeadTypesTests.FIVE)
        make_quiz_result(user, ["artistic"], ["design", "media", "philology"])  # тест — творец, а ведущие — из интересов
        profile = self.client.get(reverse("profile")).content.decode()
        self.assertEqual(self.types_line(profile), [("artistic", "Творец")])  # в профиле — сильные типы теста
        self.assertEqual(self.flash_lit(profile), "artistic")
        for url in [reverse("home"), reverse("guide"), reverse("feed"), reverse("profile")]:
            html = self.client.get(url).content.decode()
            with self.subTest(url=url):
                self.assertNotIn('class="figures', html)  # слоя фигур нет
                self.assertNotIn('class="fig ', html)

    # Баг 05.10.2026: восемь областей пяти типов, всё вручную (веса равны), тест как у Глеба
    EIGHT = {code: ("on", "manual") for code in
             ["engineering", "physics", "math", "economics", "philology", "design", "management", "law"]}
    SCORES = {"realistic": 79, "investigative": 67, "conventional": 60, "enterprising": 47,
              "artistic": 23, "social": 23}

    def test_five_manual_types_lead_types_and_test_types_in_profile(self):
        from apps.quiz.testing import make_quiz_result

        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login(self.EIGHT)
        make_quiz_result(user, ["realistic", "investigative"], ["engineering", "medicine"], scores=self.SCORES)
        html = self.client.get(reverse("feed")).content.decode()
        self.assertEqual(self.lead_types(),
                         ["realistic", "investigative", "conventional", "enterprising", "artistic"])
        self.assertNotIn('class="bar', html)  # на ленте полос нет
        self.assertNotIn('class="fig ', html)  # фигур нет
        profile = self.client.get(reverse("profile")).content.decode()
        # Сильные типы теста по порядку, через «и»; лучи вспышки — они же
        self.assertEqual(self.types_line(profile), [("realistic", "Практик"), ("investigative", "Исследователь")])
        self.assertIn('Практик</span> и <span class="fill is-on c--investigative">Исследователь</span>.', profile)
        self.assertEqual(self.flash_lit(profile), "realistic investigative")

    def test_high_test_percent_without_checked_area_still_in_profile(self):
        from apps.quiz.testing import make_quiz_result

        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["social"], ["psychology"], scores={**self.SCORES, "social": 95})
        self.assertEqual(self.lead_types(), ["investigative"])  # плитки гайда — по отмеченным областям (IT — исследователь)
        profile = self.client.get(reverse("profile")).content.decode()
        self.assertEqual(self.types_line(profile), [("social", "Социальный")])  # профиль — по тесту
        self.assertEqual(self.flash_lit(profile), "social")

    def test_feed_lead_names_without_comment_text(self):
        from apps.quiz.testing import make_quiz_result

        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["investigative"], ["it"])
        response = self.client.get(reverse("feed"))
        self.assertEqual(self.lead_types(), ["investigative"])  # IT — исследователь
        self.assertNotContains(response, "cycle сдвигается")  # комментарий шаблона не вылез на страницу
        self.assertNotContains(response, "{#")

    def test_guest_without_interests_no_figures(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        feed = self.client.get(reverse("feed"))
        self.assertNotIn("figure_areas", feed.context)  # фигур больше нет
        self.assertNotIn("featured", feed.context)  # витрины тоже


class UniversityAreasTests(PagesTestCase):
    """Области вуза: порядок (выбранные первыми), строки программ на странице вуза (плитки «Области» и чипов
    карточек больше нет). Цвет типа у всех, отметка и скрытый текст «выбрана вами» — только у выбранных."""

    # код направления → сколько программ; области: история (social), дизайн (artistic), архитектура (realistic),
    # биология (investigative), математика (conventional), медиа и филология (artistic)
    BIG = {"39.03.01": 7, "54.03.01": 6, "07.03.01": 5, "05.03.01": 4, "01.03.01": 3, "42.03.01": 2, "45.03.01": 1}

    def big(self):
        university = University.objects.create(name="Большой", slug="big", city="Казань")
        for code, count in self.BIG.items():
            direction = Direction.objects.filter(code=code).first() or Direction.objects.create(code=code, name=code)
            for n in range(count):
                self.program(university, direction, f"{code} №{n}")
        return university

    def test_order_chosen_first_then_by_programs_then_name(self):
        from apps.quiz import services as quiz_services
        codes = [c for c, n in self.BIG.items() for _ in range(n)]
        every = quiz_services.top_areas(codes, quiz_services.all_areas(), n=None, marked=["philology", "math"])
        self.assertEqual([a["code"] for a in every],
                         ["math", "philology", "history", "design", "architecture", "biology", "media"])
        self.assertEqual([a["marked"] for a in every], [True, True] + [False] * 5)
        # Равное число программ — по названию
        tie = quiz_services.top_areas(["54.03.01", "07.03.01"], quiz_services.all_areas(), n=None)
        self.assertEqual([a["name"] for a in tie], sorted(a["name"] for a in tie))

    def test_university_rows_colored_chosen_only_marked(self):
        self.big()
        self.login({"philology": ("on", "manual")})
        response = self.client.get(reverse("university_detail", args=["big"]))
        html = response.content.decode()
        self.assertNotIn("uni-areas", html)  # плитки «Области» нет
        self.assertNotIn("university_areas", response.context)
        rows = markup.program_rows(html)
        chosen = [(cls, hidden, name) for cls, is_chosen, hidden, name in rows if is_chosen]
        self.assertEqual(chosen, [(" c--artistic", True, "45.03.01 №0")])  # только программа филологии
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in rows))  # цвет типа у всех строк

    def test_university_rows_guest_colored_none_chosen(self):
        self.big()
        rows = markup.program_rows(self.client.get(reverse("university_detail", args=["big"])).content.decode())
        self.assertEqual(len(rows), sum(self.BIG.values()))
        self.assertFalse(any(is_chosen or hidden for _, is_chosen, hidden, _ in rows))
        self.assertTrue(all(cls.startswith(" c--") for cls, *_ in rows))

    def test_one_area(self):
        self.program(self.a, self.phys, "Физика")
        response = self.client.get(reverse("university_detail", args=["a"]))
        self.assertNotIn("university_areas", response.context)
        self.assertNotIn("more-note", response.content.decode())
        self.assertEqual(markup.program_rows(response.content.decode()), [(" c--investigative", False, False, "Физика")])

    def test_no_areas(self):
        response = self.client.get(reverse("university_detail", args=["a"]))
        self.assertNotContains(response, "Области пока не указаны.")  # плитки «Области» нет
        self.assertNotContains(response, "card__tags")

    def test_podbor_colored_for_all_without_chosen_mark(self):
        # Экономика в подборе через временный фильтр ?areas= — показывается, не выбрана: цветная, без подложки
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        url = reverse("podbor") + "?areas=physics&areas=economics"
        session = self.client.session
        session["recs_interests"] = {"physics": {"state": "on", "source": "manual"}}
        session.save()
        # Строки программ (components/_program_line.html): область короткая и залита цветом своего типа у всех —
        # и без баллов (группа «Без оценки»), и с баллами; «выбрано вами» в подборе не помечается
        line = r'<p class="pname"><a [^>]*>([^<]*)</a></p>\s*<p class="pmeta">.*?<span class="a fill is-on c--(\w+)">([^<]*)</span>'
        for exams in (None, EXAMS):
            if exams:
                session["exam_scores"] = exams
                session.save()
            html = self.client.get(url).content.decode()
            rows = {name: (code, short) for name, code, short in re.findall(line, html)}
            self.assertEqual(rows, {"Физика": ("investigative", "Физика"), "Экономика": ("conventional", "Экономика")})
            self.assertNotIn("выбрана вами", html)


class WordingTests(PagesTestCase):
    """Два понятия не смешиваем: «области» (фильтр, чипы, плитки) и «типы интересов» (тест, полосы)."""

    def test_podbor_filter_texts(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.a, self.econ, "Экономика", SAFE)  # одна из двух областей, а не все
        self.login({"physics": ("on", "manual")})
        html = self.client.get(reverse("podbor")).content.decode()
        self.assertIn('<legend class="podbor-panel__title">Области</legend>', html)
        self.assertIn('по <button type="button" aria-expanded="false" aria-controls="panel-areas" '
                      'data-sentence-toggle><span data-live="s-areas">физике</span></button>', html)  # дательный падеж
        self.assertNotIn("Интересы</legend>", html)
        self.assertNotIn("Отметьте, что интересно", html)

    def test_feed_without_types_card(self):
        """Карточки «Ваши типы интересов» на ленте больше нет; «интересы» и «типы» по-прежнему не смешиваются."""
        from apps.quiz.testing import make_quiz_result
        self.program(self.a, self.cs, "IT", SAFE)
        user = self.login({"it": ("on", "manual")})
        make_quiz_result(user, ["investigative"], ["it"])
        html = self.client.get(reverse("feed")).content.decode()
        self.assertNotIn("Ваши типы интересов", html)
        self.assertNotIn("Ваши интересы", html)

    def test_guide_texts(self):
        html = self.client.get(reverse("guide")).content.decode()
        self.assertIn('id="step-interests-title">Выберите интересующие направления', html)
        self.assertNotIn('Мои области', html)
        self.assertNotIn("Мои интересы", html)

    def test_plural_forms_python_and_js_agree(self):
        """Склонение «программа/программы/программ»: Python (podbor.services.plural, фильтр plural) и JS (home.js)."""
        import pathlib
        from apps.podbor.services import plural
        expected = {1: "программа", 2: "программы", 5: "программ", 11: "программ", 21: "программа", 22: "программы",
                    25: "программ", 111: "программ", 112: "программ", 101: "программа"}
        for n, word in expected.items():
            self.assertEqual(plural(n, "программа", "программы", "программ"), word, n)
        from django.template import Context, Template
        for n, word in expected.items():
            out = Template('{% load recs_tags %}{{ n|plural:"программа,программы,программ" }}').render(Context({"n": n}))
            self.assertEqual(out, word, n)
        # Живой фильтр своей копии не держит: «Найдено N программ» берёт из ответа сервера (тот же фильтр plural)
        js = pathlib.Path("static/js/live-filter.js").read_text()
        self.assertNotIn("const plural = ", js)
        self.assertIn("doc.querySelector('[data-live-status]')?.textContent", js)
        # JS-копии: те же формы и те же условия (проверить числа без запуска JS нельзя, поэтому сверяем правила)
        home = pathlib.Path("static/js/home.js").read_text()  # главная: области и программы
        for rule in ("n10 === 1 && n100 !== 11", "n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14)",
                     "plural(programs, 'программа', 'программы', 'программ')",
                     "plural(programs, 'программу', 'программы', 'программ')",
                     "plural(checked.length, 'область', 'области', 'областей')"):
            self.assertIn(rule, home)
        service = pathlib.Path("apps/podbor/services.py").read_text()
        self.assertIn("n % 10", service)

    def test_marked_default_false_and_annotate_sets_it(self):
        from apps.podbor import services as podbor_services
        from apps.recs.scoring import annotate
        program = self.program(self.a, self.phys, "Физика", SAFE)
        program = podbor_services.programs_queryset().get(pk=program.pk)
        raw = podbor_services.evaluate(program, podbor_services.empty_exams(), self.profile().all_areas)
        self.assertIs(raw["marked"], False)  # у любого item из evaluate() ключ есть
        self.assertIs(annotate(dict(raw), self.profile())["marked"], False)
        self.assertIs(annotate(dict(raw), self.profile(interests={"physics": ("on", "manual")}))["marked"], True)


class PaperPagesTests(PagesTestCase):
    """Остальные страницы на бумаге (docs/redesign-v5/PROMPT.md, 6.9): шапка как в профиле, без карточек, плиток
    и сетки композиций; формы на полях 3.6, ошибка — тихой строкой под полем."""

    GONE = ('class="card', 'class="compose', 'class="auth"', 'class="section', "chance", 'class="list', "keep__",
            "scale__", "chapter", 'class="lead"', 'class="prose')

    def assert_paper(self, response, title):
        html = response.content.decode()
        self.assertIn('<div class="page-bar">', html)
        self.assertRegex(html, r'<h1 class="(big|big big--doc|display guide__title)" id="(sheet|guide)-title">' + re.escape(title))
        for gone in self.GONE:
            self.assertNotIn(gone, html, gone)

    def test_public_pages(self):
        pages = {"guide": "Подберите вуз по баллам ЕГЭ", "about": "Команда Вузорения", "login": "Вход",
                 "register": "Регистрация", "password_reset": "Восстановление пароля", "exams": "Баллы ЕГЭ",
                 "privacy": "Политика обработки персональных данных", "terms": "Пользовательское соглашение",
                 "consent": "Согласие на обработку персональных данных"}
        for name, title in pages.items():
            with self.subTest(page=name):
                response = self.client.get(reverse(name))
                self.assertEqual(response.status_code, 200)
                self.assert_paper(response, title)
        missing = self.client.get("/no-such-page/")
        self.assertEqual(missing.status_code, 404)
        self.assertContains(missing, '<p class="label">404</p>', status_code=404)
        self.assertContains(missing, '<h1 class="big" id="sheet-title">Такой страницы нет</h1>', status_code=404)

    def test_settings_pages(self):
        self.login()
        for name, title in {"profile_edit": "Настройки", "profile_email": "Смена почты",
                            "profile_password": "Смена пароля", "profile_delete": "Удаление аккаунта"}.items():
            with self.subTest(page=name):
                self.assert_paper(self.client.get(reverse(name)), title)

    def test_form_error_quiet_line_under_field(self):
        response = self.client.post(reverse("register"), {"email": "x@example.com", "name": "Аня",
                                                          "password1": "pass12345!", "password2": "other12345!"})
        html = response.content.decode()
        self.assertIn('<form method="post" class="form sheet__form" novalidate>', html)
        self.assertRegex(html, r'aria-invalid="true"[^>]*>\s*(<p[^>]*field__hint[^>]*>.*?</p>\s*)?<p class="field__error" id="id_\w+_error">')
        import pathlib
        components = pathlib.Path("static/css/components.css").read_text()
        self.assertNotIn('content: "!"', components)  # без значка «!» в круге
        self.assertIn(".field__error,\n.form__error { font-size: 14px; line-height: 1.4; color: var(--danger); }", components)

    def test_guide_types_as_rows_with_phrases(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        html = self.client.get(reverse("guide")).content.decode()
        self.assertIn('<div class="prog guide-type c--investigative">', html)
        self.assertIn('<span class="fill is-on">Исследователь</span>', html)
        self.assertIn('<p class="pmeta">Разбираться, как всё устроено · Физика и энергетика</p>', html)
        self.assertEqual(html.count('<h2 class="big"'), 5)  # пять глав
        # Глава 5 называет кнопки сайта, а не прежние значки
        self.assertIn("Сохраняйте программы кнопкой «В список», а вузы — кнопкой «Нравится».", html)
        self.assertNotIn("закладкой", html)
        for name in ("terms", "privacy"):  # опечатка «2026 г..» исправлена
            page = self.client.get(reverse(name)).content.decode()
            self.assertIn("Действует с 6 октября 2026 г. ", page)
            self.assertNotIn("г..", page)
        self.assertFalse(__import__("pathlib").Path("templates/components/_chance.html").exists())


class HeaderFooterTests(PagesTestCase):
    """Шапка и подвал (docs/redesign-v5/PROMPT.md, 6.1)."""

    def test_header_links_search_and_login(self):
        html = self.client.get(reverse("podbor")).content.decode()
        header = html[html.index('<header class="site-header">'):html.index("</header>")]
        self.assertIn(f'href="{reverse("podbor")}" class="site-header__link" aria-current="page">Подбор', header)
        self.assertIn(">Вузы</a>", header)
        self.assertIn(">Тест</a>", header)
        self.assertNotIn(reverse("guide"), header)  # «Как пользоваться» — в подвале
        self.assertIn(f'method="get" action="{reverse("feed")}"', header)  # поиск ищет вузы
        self.assertIn('placeholder="Найти вуз"', header)
        self.assertIn("data-theme-toggle", header)
        self.assertIn(f'href="{reverse("login")}" class="btn btn--text btn--sm site-header__wide">Войти', header)
        self.login()
        header = self.client.get(reverse("podbor")).content.decode()
        self.assertIn(f'href="{reverse("profile")}" class="btn btn--text btn--sm site-header__wide">Профиль', header)

    def test_feed_search_keeps_query(self):
        response = self.client.get(reverse("feed") + "?q=МГУ")
        self.assertContains(response, 'id="site-search-q" name="q" placeholder="Найти вуз" autocomplete="off" spellcheck="false" value="МГУ"')

    def test_footer_links_source_and_wordmark(self):
        html = self.client.get(reverse("home")).content.decode()
        footer = html[html.index('<footer class="site-footer">'):html.index("</footer>")]
        for name in ("guide", "about", "privacy", "terms", "podbor", "feed", "quiz"):
            self.assertIn(f'href="{reverse(name)}"', footer)
        self.assertIn(">Как это работает</a>", footer)
        self.assertIn("Проходные баллы с сайтов вузов, приём ", footer)
        self.assertIn('class="wordmark site-footer__mark">Вузорение', footer)
        # Вспышка: все шесть лучей по очереди при появлении
        self.assertIn('data-lit="realistic investigative artistic social enterprising conventional"', footer)
        self.assertIn('data-play="view"', footer)


class PodborPaperTests(PagesTestCase):
    """Подбор на бумаге (docs/redesign-v5/PROMPT.md, 6.5): фраза-фильтр, вкладки групп, строки программ."""

    def page(self, query=""):
        return self.client.get(reverse("podbor") + query)

    def guest_exams(self):
        session = self.client.session
        session["exam_scores"] = EXAMS
        session.save()

    def test_initials_not_torn_from_surname(self):
        """«им. Н. Э. Баумана» переносится только целиком: неразрывные пробелы после «им.»/«имени» и инициалов —
        в коротком и полном имени на странице вуза, в ленте и в строке программы. В атрибутах поиска — обычные."""
        from apps.catalog.labels import glue_initials

        nb = " "
        self.assertEqual(glue_initials("МГТУ им. Н. Э. Баумана"), f"МГТУ им.{nb}Н.{nb}Э.{nb}Баумана")
        self.assertEqual(glue_initials("университет имени М. В. Ломоносова"), f"университет имени{nb}М.{nb}В.{nb}Ломоносова")
        self.assertEqual(glue_initials("МГУ им. Ломоносова"), f"МГУ им.{nb}Ломоносова")
        self.assertEqual(glue_initials("НИУ ВШЭ"), "НИУ ВШЭ")
        uni = University.objects.create(name="Университет имени Н. Э. Баумана", short_name="МГТУ им. Н. Э. Баумана",
                                        slug="bm", city="Москва")
        self.program(uni, self.phys, "Физика", SAFE)
        short, full = f"МГТУ им.{nb}Н.{nb}Э.{nb}Баумана", f"Университет имени{nb}Н.{nb}Э.{nb}Баумана"
        page = self.client.get(reverse("university_detail", args=["bm"])).content.decode()
        self.assertIn(f'id="uni-title">{short}</h1>', page)
        self.assertIn(f'<p class="uni-fullname">{full}</p>', page)
        feed = self.client.get(reverse("feed")).content.decode()
        self.assertIn(f">{short}</a><small>{full}</small>", feed)
        self.assertIn('data-short="МГТУ им. Н. Э. Баумана"', feed)
        self.guest_exams()
        self.assertIn(f"<b>{short}</b>", self.page("?all=1").content.decode())

    def test_uni_title_fits_its_longest_word(self):
        """Кегль имени вуза — по самому длинному неразрывному куску (--word, ширина в em): «им. Лобачевского» с «им.»
        держится вместе, поэтому кусок один; короткие имена дают маленькое число и кегль не меняют."""
        from apps.catalog.labels import widest_em

        self.assertEqual(widest_em("ННГУ им. Лобачевского"), "8.45")  # «им. Лобачевского» шире «ННГУ»
        self.assertEqual(widest_em("МГТУ им. Н. Э. Баумана"), "8.30")
        self.assertEqual(widest_em("ЮФУ"), "2.22")
        self.assertEqual(widest_em(""), "1.00")
        uni = University.objects.create(name="Нижегородский университет", short_name="ННГУ им. Лобачевского",
                                        slug="unn", city="Нижний Новгород")
        html = self.client.get(reverse("university_detail", args=[uni.slug])).content.decode()
        self.assertIn('<h1 class="giant uni-name uni-name--long" style="--word: 8.45" id="uni-title">', html)

    def test_uni_summary_numbers_in_words(self):
        """Абзац под названием вуза (PROMPT 6.7): числа до десяти словами, падеж после «по», «Обе/Все/Она»."""
        from apps.catalog.labels import uni_summary

        def text(*args):
            s = uni_summary(*args)
            return " ".join(filter(None, [s["lead"], s["rest"]])), s["ask_exams"]
        self.assertEqual(text(40, 2, 2, True, True), ("40 программ. Две из них в ваших областях, по обеим ваших баллов хватает.", False))
        self.assertEqual(text(40, 5, 3, True, True), ("40 программ. Пять из них в ваших областях, по трём из них ваших баллов хватает.", False))
        self.assertEqual(text(40, 3, 0, True, True), ("40 программ. Три из них в ваших областях, по ним пока не хватает баллов.", False))
        self.assertEqual(text(7, 7, 7, True, True), ("Семь программ. Все в ваших областях, по всем ваших баллов хватает.", False))
        self.assertEqual(text(21, 11, 1, True, True), ("21 программа. 11 из них в ваших областях, по одной из них ваших баллов хватает.", False))
        self.assertEqual(text(40, 2, 0, True, False), ("40 программ. Две из них в ваших областях.", True))  # + «Введите баллы…»
        self.assertEqual(text(40, 2, 2, False, True), ("40 программ.", False))  # областей нет — только число
        self.assertEqual(text(0, 0, 0, True, True), ("Программ пока нет.", False))

    def test_labels(self):
        from apps.catalog import labels

        self.assertEqual(labels.areas_dative([]), "всем областям")
        self.assertEqual(labels.areas_dative(["medicine", "psychology"]), "медицине и психологии")
        self.assertEqual(labels.areas_dative(["design"]), "дизайну")
        self.assertEqual(labels.areas_dative(["it", "math", "law"]), "3 областям")  # от трёх — числом
        self.assertEqual(labels.areas_dative(["it", "math", "law", "media", "design"]), "5 областям")
        self.assertEqual(labels.areas_dative(["x"] * 21), "21 области")
        self.assertEqual(labels.areas_dative(["x"] * 21, total=30), "21 области")
        self.assertEqual(labels.areas_dative(["it", "math", "law"], total=3), "всем областям")  # все = ни одной
        narrow = labels.AREAS_LISTED_NARROW  # телефон: словами одна область, от двух — числом
        self.assertEqual(labels.areas_dative(["design"], total=16, listed=narrow), "дизайну")
        self.assertEqual(labels.areas_dative(["history", "design"], total=16, listed=narrow), "2 областям")
        self.assertEqual(labels.areas_dative([], listed=narrow), "всем областям")
        self.assertEqual(labels.city_in("Казань"), "Казани")
        self.assertEqual(labels.city_in("Ростов-на-Дону"), "Ростове-на-Дону")
        self.assertEqual(labels.city_in("Сочи"), "городе Сочи")  # формы нет в словаре
        self.assertEqual(labels.city_in(""), "любом городе")
        self.assertEqual(labels.area_short("biology", "Биология и экология"), "Биология")
        self.assertEqual(labels.area_short("new", "Новая область"), "Новая область")
        from apps.catalog.models import University
        for city in University.objects.values_list("city", flat=True).distinct():
            self.assertIn(city, labels.CITY_IN)  # у городов из базы форма есть

    def test_best_three_sum(self):
        from apps.podbor.services import best_three_sum

        self.assertIsNone(best_three_sum({"scores": {}}))
        self.assertEqual(best_three_sum({"scores": {"russian": 96, "biology": 98, "chemistry": 92, "math": 74},
                                         "bonus": 5}), 286)  # без достижений и без четвёртого предмета
        self.assertEqual(best_three_sum({"scores": {"russian": 80, "math": 70}}), 150)

    def sentence(self, html):
        """Текст фразы, как его читает экранный диктор: телефонная форма областей скрыта (display: none)."""
        start = html.index('<p class="sentence ')
        part = re.sub(r'<span class="sentence__narrow">[^<]*</span>', "", html[start:html.index("</p>", start)])
        return re.sub(r"<[^>]+>", "", part)

    def test_unfit_by_subjects_line(self):
        """Программы, где не подошли предметы, в группах не видны: тихая строка «N программ не подходят по предметам»
        («по предметам» — к баллам); пустая выдача из-за предметов не советует менять город и области."""
        self.program(self.a, self.phys, "Физика", SAFE)  # русский и математика
        self.program(self.b, self.econ, "Экономика", SAFE)
        session = self.client.session
        session["exam_scores"] = {"scores": {"russian": 80, "chemistry": 80}, "bonus": 0, "is_estimate": True}
        session.save()
        html = self.page("?all=1").content.decode()
        self.assertIn('<p class="results__unfit">2 программы не подходят <a href="/exams/?next=%2Fpodbor%2F%3Fall%3D1" '
                      'data-exams-open>по предметам</a></p>', html)
        self.assertIn("Программы не найдены", html)
        self.assertNotIn("Измените город, области или другие фильтры.", html)
        # Есть подходящие — строка под вкладками; одна программа — «не подходит»
        session["exam_scores"] = EXAMS
        session.save()
        self.program(self.b, self.econ, "Химия", SAFE)
        from apps.scores.models import ProgramSubject
        chem = Program.objects.get(name="Химия")
        ProgramSubject.objects.filter(program=chem).delete()
        ProgramSubject.objects.create(program=chem, subject=self.subjects["chemistry"])
        html = self.page("?all=1").content.decode()
        self.assertIn('<p class="results__unfit">1 программа не подходит <a href="/exams/?next=', html)
        self.assertLess(html.index("results__unfit"), html.index("results__group"))
        # Предметы ни при чём — прежний совет
        empty = self.page("?city=Москва&areas=physics").content.decode()
        self.assertIn("Измените город, области или другие фильтры.", empty)
        self.assertNotIn("results__unfit", empty)

    def test_bad_param_drops_only_itself(self):
        """Неверный параметр в адресе (город без программ, «abc» в цене, неизвестная область) отбрасывает только себя:
        «Мои области» и остальные фильтры остаются (раньше — «по всем областям в любом городе»)."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.phys, "Физика в Москве", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")})
        self.assertIn("по физике в любом городе", self.sentence(self.page("?city=Томск").content.decode()))
        page = self.page("?city=Москва&max_fee=abc").content.decode()
        self.assertIn("по физике в Москве", self.sentence(page))
        self.assertIn("по физике в Москве", self.sentence(self.page("?areas=nope&city=Москва").content.decode()))
        self.assertIn("по экономике в Москве", self.sentence(self.page("?areas=economics&areas=nope&city=Москва").content.decode()))
        self.assertIn("по физике в любом городе", self.sentence(self.page("?place=nope").content.decode()))

    def test_sentence_states(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.program(self.b, self.design, "Дизайн", SAFE)
        self.assertEqual(self.sentence(self.page().content.decode()),
                         "Программы по всем областям в любом городе для суммы введите баллы")
        self.guest_exams()
        two = self.page("?areas=physics&areas=economics&only_areas=on&city=Москва").content.decode()
        self.assertEqual(self.sentence(two), "Программы по физике и экономике в Москве для суммы 160")
        self.program(self.a, self.cs, "Информатика", SAFE)
        three = "&".join(f"areas={c}" for c in ("physics", "economics", "design"))
        self.assertEqual(self.sentence(self.page(f"?{three}&only_areas=on&city=Долгопрудный").content.decode()),
                         "Программы по 3 областям в Долгопрудном для суммы 160")  # от трёх — числом
        every = f"{three}&areas=it"  # все четыре области, где есть программы, — как ни одной
        self.assertEqual(self.sentence(self.page(f"?{every}&only_areas=on").content.decode()),
                         "Программы по всем областям в любом городе для суммы 160")

    def test_sentence_rows_and_two_area_forms(self):
        """Строки фразы — разметкой: две строки-блока (десктоп), внутри части (телефон — четыре строки).
        Две области: на десктопе словами, на телефоне числом; вторая форма скрыта CSS, текст один на каждую ширину."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.program(self.b, self.design, "Дизайн", SAFE)
        html = self.page("?areas=physics&areas=economics&only_areas=on&city=Москва").content.decode()
        self.assertIn('<p class="sentence sentence--rows"><span class="sentence__row"><span class="sentence__seg">Программы'
                      '</span> <span class="sentence__seg">по <button', html)
        self.assertIn('<span data-live="s-areas"><span class="sentence__wide">физике и экономике</span>'
                      '<span class="sentence__narrow">2 областям</span></span>', html)
        self.assertIn('</span></span> <span class="sentence__row"><span class="sentence__seg">в <button', html)
        self.assertIn('</button></span> <span class="sentence__seg">для суммы <button', html)
        self.assertEqual(self.sentence(html), "Программы по физике и экономике в Москве для суммы введите баллы")
        one = self.page("?areas=physics&only_areas=on").content.decode()
        self.assertIn('<span data-live="s-areas">физике</span>', one)  # одна область — одна форма на всех ширинах
        self.assertNotIn("data-reserve>Программы", html)
        self.assertNotIn('<p class="sentence sentence--rows" data-reserve', html)  # резерва у фразы больше нет

    def test_panels_open_by_one_mechanism(self):
        """Раскрытие одним механизмом (design/motion, этап 2): панель — в обёртке .fold (id и data-sentence-panel у неё),
        переход только в общем .fold (components.css, --dur-ui), у sentence.js своего механизма нет — он зовёт fold.js.
        Без JS у .fold правил нет — панели раскрыты."""
        import pathlib
        self.program(self.a, self.phys, "Физика", SAFE)
        html = self.page().content.decode()
        for panel, tag in (("panel-areas", "fieldset"), ("panel-city", "fieldset"), ("panel-sum", "div"), ("panel-more", "div")):
            self.assertRegex(html, rf'<div class="fold" id="{panel}" data-sentence-panel><div>\s*<{tag} class="podbor-panel">')
        self.assertNotIn("podbor-panel__clip", html)
        self.assertIn("js/fold.js", html)
        pages = pathlib.Path("static/css/pages.css").read_text()
        self.assertNotIn(".podbor-panel:not(.is-open)", pages)
        self.assertNotIn("grid-template-rows", pages)  # своего раскрытия у панелей нет
        components = pathlib.Path("static/css/components.css").read_text()
        self.assertIn(".js .fold { display: grid; grid-template-rows: 0fr; transition: grid-template-rows var(--dur-ui) var(--ease-ui-close); }", components)
        self.assertNotIn("html:not(.js) .fold", components)
        sentence = pathlib.Path("static/js/sentence.js").read_text()
        self.assertIn("window.vzFold.set(panel, open, options);", sentence)
        # Смена панели панелью — замена на месте (23.10): старая сразу, новая растёт от её высоты; не «обе одновременно»
        self.assertIn("window.vzFold.swap(others.map(panelOf), panelOf(toggle));", sentence)
        self.assertNotIn("is-swap", components)
        self.assertNotIn("transitionend", sentence)
        self.assertNotIn("is-settled", sentence)

    def test_all_areas_is_the_same_filter_as_none(self):
        """Все области — без отбора по областям: программа вне областей видна, число то же, отметки остаются."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        east = Direction.objects.create(code="58.03.01", name="Востоковедение и африканистика")  # ни в одной области
        self.program(self.b, east, "Востоковедение")
        none = self.page("?only_areas=on")
        every = self.page("?areas=physics&areas=economics&only_areas=on")
        self.assertEqual(none.context["result"]["total"], 3)
        self.assertEqual(every.context["result"]["total"], none.context["result"]["total"])
        self.assertEqual(every.context["result"]["shown"], none.context["result"]["shown"])
        self.assertContains(every, 'value="economics" checked>')  # выбор всех не сброшен в «ничего»
        self.assertNotContains(none, 'value="economics" checked>')
        self.assertEqual(self.page("?areas=physics&only_areas=on").context["result"]["total"], 1)

    def test_city_choices_only_with_programs(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        University.objects.create(name="Пустой", slug="empty", city="Нижний Новгород")  # вуз есть, программ нет
        response = self.page()
        cities = [value for value, _ in response.context["form"].fields["city"].choices]
        self.assertEqual(cities, ["", "Долгопрудный"])

    def test_city_and_place_are_radios(self):
        """Город и места — один компонент: абзац .fill-радиокнопок через запятую (components/_choices.html), без <select>."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        html = self.page("?city=Москва&place=budget&only_areas=on").content.decode()
        self.assertNotIn("<select", html)
        self.assertNotIn('class="select"', html)
        self.assertNotIn("choices__item", html)  # колоночного списка с линиями больше нет
        self.assertNotIn("js/select.js", html)  # выпадающий список остался только в настройках профиля
        self.assertIn('<div class="fold" id="panel-city" data-sentence-panel><div>\n      <fieldset class="podbor-panel">', html)
        self.assertIn('<legend class="podbor-panel__title">Город</legend>', html)
        radio = '<span class="item"><label class="fill"><input type="radio" class="visually-hidden" name="{}" value="{}"{}>{}</label>'
        self.assertIn('<p class="cloud" data-choices>' + radio.format("city", "", "", "Любой город") + ",</span> <span class=\"item\">",
                      html)
        self.assertIn(radio.format("city", "Долгопрудный", "", "Долгопрудный") + ",</span> <span class=\"item\">", html)
        self.assertIn(radio.format("city", "Москва", " checked", "Москва") + "</span></p>", html)
        self.assertIn(radio.format("place", "any", "", "Бюджет и платное") + ",</span> <span class=\"item\">", html)
        self.assertIn(radio.format("place", "budget", " checked", "только бюджет"), html)
        self.assertIn(radio.format("place", "paid", "", "только платное"), html)
        self.assertRegex(html, r"data-fee-field hidden")  # только бюджет — поле цены не нужно
        self.login()
        self.assertContains(self.client.get(reverse("profile_edit")), "js/select.js")
        self.client.logout()

    def test_form_without_js_sends_city(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        response = self.client.post(reverse("interests_save"), {"only_areas": "on", "city": "Москва", "place": "any",
                                                                "max_fee": ""}, follow=True)
        self.assertEqual(response.context["result"]["total"], 1)
        self.assertEqual(response.context["sentence_city"], "Москве")
        self.assertContains(response, 'name="city" value="Москва" checked>')

    def test_found_and_reserve_on_first_load(self):
        """«Найдено N программ» — в HTML сразу, без live-filter.js; варианты слов для резерва высоты — в разметке."""
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        html = self.page().content.decode()
        self.assertIn('data-live-status data-busy="Обновляем программы…" data-longest="Обновляем программы…|Найдено 1000 программ">Найдено 2 программы</p>',
                      html)
        self.assertNotIn("{#", html)  # многострочный комментарий шаблона не попал на страницу
        self.assertIn('<div class="sentence-actions" data-reserve>', html)
        # Сбрасывать нечего — кнопка в разметке, но скрыта: место под неё резервируется
        self.assertRegex(html, r'<button type="submit" formaction="/[^"]+" formnovalidate class="btn btn--text btn--sm" '
                               r'data-reserve-show hidden>Сбросить фильтры</button>')
        self.assertIn(">Найдено 1 программа</p>", self.page("?areas=physics&only_areas=on").content.decode())

    def test_areas_cloud_like_home(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)
        response = self.page("?areas=economics&only_areas=on")
        self.assertEqual([a["code"] for a in response.context["area_choices"]], ["physics", "economics"])  # порядок базы
        self.assertContains(response, '<label class="fill c--conventional"><input type="checkbox" class="visually-hidden" '
                                      'name="areas" value="economics" checked>Экономика и финансы</label>')
        self.assertContains(response, 'aria-controls="panel-areas"')
        self.assertContains(response, 'id="panel-more" data-sentence-panel')  # «Ещё условия»: места, цена, вузы
        for field in ('name="place"', 'name="max_fee"', "data-unis-open", 'name="city"'):
            self.assertContains(response, field)
        self.assertContains(response, "js/sentence.js")

    def test_tabs_only_non_empty_groups_with_hints(self):
        from apps.podbor.services import GROUPS

        self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика мечта", DREAM)
        self.program(self.b, self.design, "Дизайн без данных")
        self.guest_exams()
        html = self.page("?all=1").content.decode()
        tabs = html[html.index('data-tabs="local"'):html.index("</nav>", html.index('data-tabs="local"'))]
        self.assertEqual(re.findall(r'href="#(\w+)">([^<]+) <span>(\d+)</span>', tabs),
                         [("safe", "Надёжно", "1"), ("dream", "Мечта", "1"), ("unknown", "Без оценки", "1")])
        hints = dict((code, hint) for code, _, hint in GROUPS)
        self.assertIn(f'<p class="tabnote">{hints["safe"]}</p>', html)
        self.assertIn(f'<p class="tabnote">{hints["dream"]}</p>', html)
        self.assertNotIn('id="real"', html)  # пустой группы нет совсем

    def test_program_lines(self):
        safe = self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика мечта", DREAM)
        dvi = self.program(self.b, self.design, "Дизайн с ДВИ", 190)  # ЕГЭ 160 → за ДВИ нужно 30
        ProgramSubject.objects.create(program=dvi, subject=self.subjects["creative"])
        self.program(self.b, self.econ, "Экономика без данных")
        self.guest_exams()
        html = self.page("?all=1").content.decode()
        self.assertIn(f'<a href="/university/a/#program-{safe.id}">Физика надёжно</a>', html)
        self.assertIn('<b>А университет</b> · бакалавриат · <span class="a fill is-on c--investigative">Физика</span>', html)
        self.assertRegex(html, r"<b>140</b>\s*<span>проходной 2025 · <em>запас \+20</em></span>")
        self.assertRegex(html, r"<b>170</b>\s*<span>проходной 2025 · <em>не хватает 10</em></span>")
        self.assertRegex(html, r"<b>190</b>\s*<span>проходной 2025 · <em>нужно за ДВИ от 30</em></span>")
        self.assertRegex(html, r'(?s)Экономика без данных</a>.*?<span class="pscore">\s*<span>нет данных</span>')
        self.assertIn('class="save" title="Войдите, чтобы сохранить">В список</a>', html)  # гость — ссылка на вход
        self.assertNotIn("Как посчитали", html)
        self.assertNotIn("program-card", html)

    def test_found_count_equals_tabs(self):
        """«Найдено N» = сумма вкладок: программы «не хватает много» и «не подходят предметы» во вкладках не видны
        и не считаются — ни при загрузке, ни в ответе живого обновления (тот же HTML, что берёт live-filter.js)."""
        self.program(self.a, self.phys, "Физика надёжно", SAFE)
        self.program(self.a, self.econ, "Экономика мечта", DREAM)
        self.program(self.b, self.design, "Дизайн без данных")
        self.program(self.b, self.econ, "Экономика далеко", LOW)  # не хватает много
        unfit = self.program(self.b, self.phys, "Физика с физикой", SAFE)
        ProgramSubject.objects.create(program=unfit, subject=self.subjects["physics"])  # физики в баллах нет
        user = self.login()
        save_user_exams(user, EXAMS["scores"], 0)

        def check(response):
            html = response.content.decode()
            tabs = html[html.index('data-tabs="local"'):html.index("</nav>", html.index('data-tabs="local"'))]
            in_tabs = sum(int(n) for n in re.findall(r"<span>(\d+)</span>", tabs))
            self.assertEqual(response.context["result"]["shown"], in_tabs)
            self.assertIn(f'data-live="results" data-total="{in_tabs}"', html)
            return in_tabs

        self.assertEqual(check(self.page("?all=1")), 3)  # надёжно, мечта, без оценки
        self.assertGreater(self.page("?all=1").context["result"]["total"], 3)  # всего после фильтров больше
        response = self.client.post(reverse("interests_save"), {"only_areas": "on", "city": "", "place": "any",
                                                                "max_fee": ""}, follow=True)
        self.assertEqual(check(response), 3)

    def test_more_button_style(self):
        for n in range(11):
            self.program(self.a, self.phys, f"Физика {n}", SAFE)
        self.guest_exams()
        html = self.page("?all=1").content.decode()
        self.assertIn('<button type="button" class="btn btn--ghost btn--sm" data-more-btn></button>', html)
        self.assertEqual(html.count("data-extra"), 2)  # видно 9 строк, остальные — «Показать ещё»


class TabsMarkupTests(PagesTestCase):
    def test_university_tabs_five_links_no_scroll_container_hint(self):
        self.program(self.a, self.phys, "Физика")
        html = self.client.get(reverse("university_detail", args=["a"])).content.decode()
        nav = html[html.index('<nav class="tabs uni-tabs"'):]
        nav = nav[:nav.index("</nav>")]
        self.assertGreaterEqual(len(re.findall(r"<a href=\"#", nav)), 3)
        # «Программы» первая (PROMPT 6.7): без хеша tabs.js открывает первую вкладку
        self.assertEqual(re.findall(r'<a href="#(\w+)"', nav), ["programs", "about", "news", "reviews"])
        self.assertIn('aria-label="Разделы страницы"', nav)


class ExamsInlineTests(PagesTestCase):
    """Баллы ЕГЭ одним встроенным блоком (components/_exams_inline.html) вместо перехода на /exams/ (этап 3а)."""

    FORM = '<form method="post" action="/exams/" class="exams-inline'

    def setUp(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика", SAFE)

    def test_block_on_podbor_uni_profile_settings_and_exams_page(self):
        podbor = self.client.get(reverse("podbor")).content.decode()
        panel = podbor[podbor.index('<div class="fold" id="panel-sum" data-sentence-panel>'):podbor.index('class="results"')]
        self.assertIn(self.FORM, panel)
        self.assertLess(podbor.index("</form>", podbor.index("data-live-form")), podbor.index('id="panel-sum"'))  # формы не вложены
        self.assertIn('<input type="hidden" name="next" value="/podbor/">', podbor)
        self.assertIn("Баллы сохранятся в этом браузере.", podbor)  # гостю — тихая строка
        self.assertIn("js/exams-autosave.js", podbor)
        for gone in ("Ввести баллы ЕГЭ", ">Изменить</a>", "podbor-exams"):
            self.assertNotIn(gone, podbor)
        # Страница вуза: «Введите баллы» — ссылкой на /exams/ (без JS), с JS показывает скрытый блок над программами
        self.login({"physics": ("on", "manual")})
        uni = self.client.get(reverse("university_detail", args=["a"])).content.decode()
        self.assertIn('<a href="/exams/?next=/university/a/%23programs" data-exams-open>Введите баллы</a>', uni)
        self.assertRegex(uni, r'<div class="uni-exams" data-exams-host hidden>\s*' + re.escape(self.FORM))
        self.assertLess(uni.index("data-exams-host"), uni.index('data-exams-refresh="programs"'))
        self.assertIn("js/exams-autosave.js", uni)
        # Профиль и настройки — блок вместо ссылки
        for name in ("profile", "profile_edit"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertIn(self.FORM, html, name)
            self.assertNotIn('href="/exams/?next=', html, name)
            self.assertNotIn("Баллы сохранятся в этом браузере.", html, name)  # вошедшему — без строки про браузер
        # Страница /exams/ — тот же блок; пришли со страницы вуза — кнопка «Готово» (вернуться туда)
        exams = self.client.get(reverse("exams") + "?next=/university/a/").content.decode()
        self.assertIn(self.FORM, exams)
        self.assertIn('<input type="hidden" name="next" value="/university/a/">', exams)
        self.assertIn("exams-inline__submit is-done\">Готово</button>", exams)

    def test_exams_header_section_follows_next(self):
        """Шапка /exams/ подсвечивает раздел, откуда пришли: профиль — «Профиль», подбор — «Подбор», вуз — «Вузы»;
        гайд и без next к подбору — ничего. На других страницах раздел — по их адресу, как раньше."""
        self.login()
        current = lambda html: re.findall(r'<a href="[^"]*" class="(?:site-header__link|btn btn--text btn--sm site-header__wide)" aria-current="page">([^<]+)</a>', html)
        cases = [("/profile/", ["Профиль"]), ("/profile/edit/", ["Профиль"]), ("/podbor/?areas=physics", ["Подбор"]),
                 ("/university/a/%23programs", ["Вузы"]), ("/guide/", []), ("https://evil.example/", ["Подбор"])]
        for next_url, sections in cases:
            html = self.client.get(reverse("exams") + f"?next={next_url}").content.decode()
            self.assertEqual(current(html), sections, next_url)
        self.assertEqual(current(self.client.get(reverse("podbor")).content.decode()), ["Подбор"])
        self.assertEqual(current(self.client.get(reverse("profile")).content.decode()), ["Профиль"])
        self.assertEqual(current(self.client.get(reverse("guide")).content.decode()), [])

    def test_exams_page_says_where_you_came_from(self):
        """Подпись /exams/ — место по next, кнопка без баллов «Подобрать программы» только из подбора."""
        self.a.short_name = "МГТУ им. Н. Э. Баумана"
        self.a.save()
        cases = [("/profile/", "Профиль", "Готово"), ("/profile/edit/", "Профиль", "Готово"),
                 ("/guide/", "Как пользоваться", "Готово"), ("/university/a/%23programs", "МГТУ им.\u00a0Н.\u00a0Э.\u00a0Баумана", "Готово"),
                 ("/podbor/?areas=physics", "Подбор", "Подобрать программы"), ("", "Подбор", "Подобрать программы"),
                 ("/university/nope/", "Подбор", "Готово"), ("https://evil.example/", "Подбор", "Подобрать программы")]
        for next_url, label, button in cases:
            html = self.client.get(reverse("exams") + (f"?next={next_url}" if next_url else "")).content.decode()
            self.assertIn(f'<p class="label">{label}</p>', html, next_url)
            self.assertIn(f'exams-inline__submit is-done">{button}</button>', html, next_url)
        self.client.post(reverse("exams"), {"subject_russian": 80})  # баллы есть — везде «Готово»
        html = self.client.get(reverse("exams") + "?next=/podbor/").content.decode()
        self.assertIn('exams-inline__submit is-done">Готово</button>', html)

    def test_filled_subjects_in_line_rest_behind_more(self):
        """Абзац (подбор): «Русский язык 90, Физика 80, Достижения 2, ещё предметы» — заполненные первыми, пустые за
        «ещё предметы», «Достижения» всегда последними и в строке только если > 0."""
        self.client.post(reverse("exams"), {"subject_russian": 90, "subject_physics": 80, "bonus": 2})
        html = self.client.get(reverse("podbor")).content.decode()
        block = markup.exams_inline(html)
        self.assertEqual(block["variant"], "para")
        self.assertEqual(block["main"], [("Русский язык", "90"), ("Физика", "80"), ("Достижения", "2")])
        self.assertIn(("Химия", ""), block["extra"])
        self.assertIn('<p class="cloud exams-inline__line" id="exams-line">', html)  # размер абзаца областей
        self.assertIn('<button type="button" class="exams-inline__more" data-exams-more data-more="ещё предметы" '
                      'data-less="скрыть" aria-expanded="false" aria-controls="exams-line">ещё предметы</button></p>', html)
        self.assertRegex(html, r'value="90"[^>]*></span><span class="exams-inline__comma">,</span></span>')  # «90,»
        line = html[html.index('id="exams-line"'):html.index("</p>", html.index('id="exams-line"'))]
        self.assertLess(line.index(">Химия<"), line.index(">Достижения<"))  # «Достижения» — после всех предметов
        self.assertIn('class="exams-inline__hint" id="exams-bonus-hint"', html)  # достижения видны — подсказка тоже
        self.assertIn('<span data-live="s-sum"><span class="num">170</span></span>', html)

    def test_zero_bonus_goes_last_into_more(self):
        self.client.post(reverse("exams"), {"subject_russian": 90, "bonus": 0})
        block = markup.exams_inline(self.client.get(reverse("podbor")).content.decode())
        self.assertEqual(block["main"], [("Русский язык", "90")])
        self.assertEqual(block["extra"][-1], ("Достижения", ""))  # 0 — пусто, «—», последним пунктом раскрытия
        html = self.client.get(reverse("podbor")).content.decode()
        self.assertIn('class="exams-inline__hint is-extra" id="exams-bonus-hint"', html)  # подсказка спрятана вместе с ними

    def test_without_scores_everything_open(self):
        html = self.client.get(reverse("podbor")).content.decode()
        block = markup.exams_inline(html)
        self.assertEqual(block["main"][0], ("Русский язык", ""))
        self.assertEqual(block["main"][-1], ("Достижения", ""))
        self.assertEqual(block["extra"], [])
        self.assertIn('class="exams-inline exams-inline--para is-all" data-exams-inline', html)
        self.assertIn('aria-expanded="true" aria-controls="exams-line">скрыть</button>', html)  # JS прячет её без баллов
        self.assertIn('<span data-live="s-sum">введите баллы</span>', html)

    def test_variant_per_page(self):
        """Абзац — подбор, страница вуза, гайд; сетка как «Мой список» — профиль, настройки, /exams/."""
        self.login({"physics": ("on", "manual")})
        pages = {"para": [reverse("podbor"), reverse("university_detail", args=["a"]), reverse("guide")],
                 "grid": [reverse("profile"), reverse("profile_edit"), reverse("exams")]}
        for variant, urls in pages.items():
            for url in urls:
                self.assertEqual(markup.exams_inline(self.client.get(url).content.decode())["variant"], variant, url)
        grid = self.client.get(reverse("profile")).content.decode()
        self.assertIn('<div class="exams-inline__grid" id="exams-line">', grid)
        self.assertIn('data-more="+ предмет" data-less="Скрыть"', grid)

    def test_fetch_save_and_errors(self):
        fetch = {"HTTP_X_REQUESTED_WITH": "fetch"}
        ok = self.client.post(reverse("exams"), {"subject_russian": 90, "subject_math": 80, "bonus": 0}, **fetch)
        self.assertEqual(ok.json(), {"ok": True})
        bad = self.client.post(reverse("exams"), {"subject_russian": 120, "subject_math": 80, "bonus": 11}, **fetch).json()
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["errors"], {"subject_russian": ["От 0 до 100"], "bonus": ["От 0 до 10"]})
        self.assertEqual(self.client.get(reverse("podbor")).context["best_sum"], 170)  # ошибка не стёрла сохранённое

    def test_without_js_form_returns_by_next(self):
        response = self.client.post(reverse("exams"), {"subject_russian": 90, "subject_math": 80, "bonus": 0,
                                                       "next": "/university/a/"})
        self.assertRedirects(response, "/university/a/", fetch_redirect_response=False)
        # Ошибка без JS — та же страница /exams/ с текстом ошибки под числом и aria-invalid
        bad = self.client.post(reverse("exams"), {"subject_russian": 120, "bonus": 0, "next": "/podbor/"}).content.decode()
        self.assertIn('aria-describedby="id_subject_russian_error" aria-invalid="true">'
                      '<span class="exams-inline__error" id="id_subject_russian_error">От 0 до 100</span>', bad)
        # После ошибки next не теряется: «Сохранить баллы» и «← Назад» ведут туда, откуда пришли (профиль, а не подбор)
        bad = self.client.post(reverse("exams"), {"subject_chemistry": 1000, "next": "/profile/"}).content.decode()
        self.assertIn('<input type="hidden" name="next" value="/profile/">', bad)
        self.assertIn('<a href="/profile/">← Назад</a>', bad)

    def test_next_is_the_page_itself(self):
        """Без JS блок уходит на /exams/ и возвращается по next — на ту же страницу: подбор с фильтрами из адреса,
        вуз — к вкладке «Программы» (#programs: якорь браузер серверу не шлёт), гайд, профиль, настройки."""
        next_of = lambda html: re.search(re.escape(self.FORM) + r'.*?name="next" value="([^"]*)"', html, re.S).group(1)
        self.assertEqual(next_of(self.client.get(reverse("podbor") + "?place=paid").content.decode()), "/podbor/?place=paid")
        self.assertEqual(next_of(self.client.get(reverse("guide")).content.decode()), "/guide/")
        self.login({"physics": ("on", "manual")})  # без баллов: у вуза просьба «Введите баллы» и скрытый блок
        uni = self.client.get(reverse("university_detail", args=["a"])).content.decode()
        self.assertEqual(next_of(uni), "/university/a/#programs")
        for name in ("profile", "profile_edit"):
            self.assertEqual(next_of(self.client.get(reverse(name)).content.decode()), reverse(name), name)
        self.assertEqual(next_of(self.client.get(reverse("exams") + "?next=/university/a/%23programs").content.decode()),
                         "/university/a/#programs")
        response = self.client.post(reverse("exams"), {"subject_russian": 90, "next": "/university/a/#programs"})
        self.assertRedirects(response, "/university/a/#programs", fetch_redirect_response=False)
