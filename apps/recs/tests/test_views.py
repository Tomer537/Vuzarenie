"""Интересы через страницы: форма подбора, ссылки, тест, вход. Номера — из плана, 12.1."""
import re
from io import StringIO

from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Direction, Program, University
from apps.quiz.models import InterestArea
from apps.quiz.testing import TYPES, finish_quiz
from apps.recs.interests import quiz_areas
from apps.recs.models import UserInterest, UserPrefs
from apps.recs.store import INTERESTS_SESSION_KEY, PREFS_SESSION_KEY, UserStore

PASSWORD = "pass12345!"


class ViewsTestCase(TestCase):
    fixtures = ["quiz"]

    @classmethod
    def setUpTestData(cls):
        # По программе в нескольких областях: чипы есть только у областей с программами
        uni = University.objects.create(name="Тестовый", slug="tu", city="Москва")
        second = University.objects.create(name="Второй", slug="second", city="Казань")
        for code, name in [("54.03.01", "Дизайн"), ("42.03.02", "Журналистика"), ("45.03.02", "Лингвистика"),
                           ("03.03.02", "Физика"), ("31.05.01", "Лечебное дело")]:
            direction = Direction.objects.create(code=code, name=name)
            Program.objects.create(university=uni, direction=direction, name=name)
        # В списке городов подбора только города с программами — Казани нужна своя
        Program.objects.create(university=second, direction=direction, name="Лечебное дело")

    def interests(self, user):
        return {i.area.code: (i.state, i.source) for i in UserInterest.objects.filter(user=user).select_related("area")}

    def save(self, areas, **fields):
        data = {"areas": areas, "only_areas": "on", "city": "", "place": "any", "max_fee": "", **fields}
        return self.client.post(reverse("interests_save"), data)

    def take_quiz(self, strong_type):
        """Пройти тест с явным типом strong_type: подходящие области — все области этого типа."""
        return self.take_quiz_types([strong_type])

    def take_quiz_types(self, types, confidence="clear"):
        """Результат теста как после прохождения (services.finish): у вошедшего — в базе, у гостя — в сессии."""
        areas = [
            a.code for t in types
            for a in InterestArea.objects.filter(main_type__code=t).order_by("name")
        ]
        user = self.client.session.get("_auth_user_id")
        user = User.objects.get(pk=user) if user else None
        finish_quiz(self.client, types, areas[:4], confidence, user=user)
        return self.client.get(reverse("quiz_result"))


class SaveViewTests(ViewsTestCase):
    def setUp(self):
        self.user = User.objects.create_user(email="u@example.com", password=PASSWORD)
        self.client.force_login(self.user)

    def test_get_not_allowed(self):
        self.assertEqual(self.client.get(reverse("interests_save")).status_code, 405)

    def test_saves_and_redirects_with_same_filters(self):
        response = self.save(["physics", "medicine"], city="Казань", place="budget", max_fee="300000")
        self.assertRedirects(
            response,
            reverse("podbor") + "?areas=physics&areas=medicine&only_areas=on&city=%D0%9A%D0%B0%D0%B7%D0%B0%D0%BD%D1%8C"
            "&place=budget&max_fee=300000",
        )
        self.assertEqual(self.interests(self.user), {"physics": ("on", "manual"), "medicine": ("on", "manual")})
        prefs = UserPrefs.objects.get(user=self.user)
        self.assertEqual((prefs.city, prefs.place, prefs.max_fee), ("Казань", "budget", 300000))

    def test_invalid_form_saves_nothing(self):
        response = self.save(["physics"], max_fee="-5")
        self.assertRedirects(response, reverse("podbor") + "?areas=physics&only_areas=on&place=any&max_fee=-5")
        self.assertEqual(self.interests(self.user), {})
        self.assertFalse(UserPrefs.objects.exists())

    def test_podbor_opens_with_saved_interests_and_prefs(self):
        self.save(["physics"], city="Казань", place="budget")
        response = self.client.get(reverse("podbor"))
        self.assertEqual(response.context["selected_areas"], ["physics"])
        form = response.context["form"]
        self.assertEqual((form["city"].value(), form["place"].value()), ("Казань", "budget"))

    def test_link_without_areas_uses_saved_interests(self):
        self.save(["physics"])
        response = self.client.get(reverse("podbor") + "?city=Москва")
        self.assertEqual(response.context["selected_areas"], ["physics"])

    def test_3_to_5_through_pages(self):
        self.take_quiz("artistic")
        self.assertEqual(self.interests(self.user), {
            "design": ("on", "quiz"), "media": ("on", "quiz"), "philology": ("on", "quiz"),
        })
        self.save(["media", "philology", "physics"])  # 3: сняла дизайн, 4: добавила физику
        self.assertEqual(self.interests(self.user)["design"], ("off", "manual"))
        self.save(["media", "philology"])             # 5: сняла физику, отмеченную вручную
        self.assertNotIn("physics", self.interests(self.user))
        self.save(["media", "philology", "physics"])
        self.take_quiz("artistic")                    # повторный тест заменяет только свои отметки
        self.assertEqual(self.interests(self.user), {
            "design": ("on", "quiz"),                 # снова в результате — «не моё» включается
            "media": ("on", "quiz"), "philology": ("on", "quiz"),
            "physics": ("on", "manual"),              # ручной выбор остался
        })
        self.assertEqual(sorted(self.client.get(reverse("podbor")).context["selected_areas"]),
                         ["design", "media", "philology", "physics"])

    def test_6_link_does_not_change_interests(self):
        self.save(["physics"], city="Казань")
        response = self.client.get(reverse("podbor") + "?areas=medicine&only_areas=on")
        self.assertEqual(response.context["selected_areas"], ["medicine"])  # показали временно
        self.assertEqual(self.interests(self.user), {"physics": ("on", "manual")})
        self.assertEqual(UserPrefs.objects.get(user=self.user).city, "Казань")


    def test_no_chips_clears_interests_everywhere(self):
        # Сценарий Глеба: тест творец, снял дизайн (стал off / manual), добавил физику, потом снял всё
        self.take_quiz("artistic")
        self.save(["media", "philology", "physics"])
        self.assertEqual(self.interests(self.user)["design"], ("off", "manual"))
        response = self.save([], city="Казань")
        self.assertRedirects(
            response, reverse("podbor") + "?only_areas=on&city=%D0%9A%D0%B0%D0%B7%D0%B0%D0%BD%D1%8C&place=any",
        )
        self.assertEqual(self.interests(self.user), {})  # удалены все записи, исключение дизайна тоже
        self.assertTrue(UserPrefs.objects.get(user=self.user).all_areas)
        self.assertEqual(UserPrefs.objects.get(user=self.user).city, "Казань")

        # Подбор без параметров — все области, чипы не отмечены
        podbor = self.client.get(reverse("podbor"))
        self.assertEqual(podbor.context["selected_areas"], [])
        self.assertTrue(podbor.context["can_reset"])  # есть что вернуть к тесту
        # Ведущих типов нет: в профиле вузы без «в ваших областях», лента — без фильтра «по вашим областям»,
        # инструкция без подсветки
        self.assertFalse(self.client.get(reverse("profile")).context["has_areas"])
        feed = self.client.get(reverse("feed"))
        self.assertFalse(feed.context["has_areas"])
        self.assertNotContains(feed, "вашим областям")
        self.assertEqual([t for t in self.client.get(reverse("guide")).context["type_tiles"] if t["marked"]], [])

        # «Сбросить фильтры» возвращает к тесту
        self.client.post(reverse("interests_reset"))
        self.assertEqual(set(self.interests(self.user)), {"design", "media", "philology"})

    def test_quiz_turns_off_all_areas(self):
        self.save([])
        self.take_quiz("artistic")
        self.assertFalse(UserPrefs.objects.get(user=self.user).all_areas)
        self.assertEqual(set(self.interests(self.user)), {"design", "media", "philology"})

    def test_cleared_interests_survive_relogin(self):
        self.take_quiz("artistic")
        self.save([])
        self.client.logout()
        self.client.post(reverse("login"), {"username": "u@example.com", "password": PASSWORD})
        self.assertEqual(self.interests(self.user), {})  # тест при входе не вернул области

    def test_all_shows_every_area_without_saving(self):
        self.save(["physics"])
        response = self.client.get(reverse("podbor") + "?all=1&areas=medicine")
        self.assertEqual(response.context["selected_areas"], [])
        self.assertEqual(response.context["result"]["total"], Program.objects.count())
        self.assertEqual(self.interests(self.user), {"physics": ("on", "manual")})

    def test_reset(self):
        self.take_quiz("artistic")
        self.save(["media", "physics"], city="Казань", place="budget")
        self.assertTrue(self.client.get(reverse("podbor")).context["can_reset"])

        self.assertEqual(self.client.get(reverse("interests_reset")).status_code, 405)
        self.assertRedirects(self.client.post(reverse("interests_reset")), reverse("podbor"))
        self.assertEqual(self.interests(self.user), {
            "design": ("on", "quiz"), "media": ("on", "quiz"), "philology": ("on", "quiz"),
        })
        prefs = UserPrefs.objects.get(user=self.user)
        self.assertEqual((prefs.city, prefs.place, prefs.max_fee), ("", "any", None))
        self.assertFalse(self.client.get(reverse("podbor")).context["can_reset"])


class QuizResultTests(ViewsTestCase):
    def test_result_areas_match_interests(self):
        user = User.objects.create_user(email="u@example.com", password=PASSWORD)
        self.client.force_login(user)
        self.take_quiz("investigative")
        response = self.client.get(reverse("quiz_result"))
        shown = [a.code for a in response.context["areas"]]
        self.assertEqual(shown, [a.code for a in quiz_areas(user.quiz_results.first())])
        self.assertEqual(set(shown), set(self.interests(user)))

    def answer(self, liked_types):
        """Результат теста с сильными типами liked_types (в порядке TYPES, как на сайте)."""
        return self.take_quiz_types([t for t in TYPES if t in liked_types])

    def test_flat_quiz_says_no_clear_type(self):
        # Тест ничего не различает: явного типа нет
        response = self.take_quiz_types([], confidence="unclear")
        self.assertEqual(response.context["top"], [])
        self.assertContains(response, "Не удалось определить тип интересов")
        html = response.content.decode()
        self.assertNotIn("type-groups", html)  # тип не определён — групп типов нет
        self.assertNotIn("is-on", html)  # сильных нет — ни один не залит
        self.assertEqual(self.client.get(reverse("podbor")).context["selected_areas"], [])  # и чипов нет

    def test_headline_names_strong_types_like_chips(self):
        for liked, names in [
            ({"artistic"}, ["Творец"]),
            ({"realistic", "investigative"}, ["Практик", "Исследователь"]),
            ({"realistic", "investigative", "artistic"}, ["Практик", "Исследователь", "Творец"]),
        ]:
            with self.subTest(liked=liked):
                response = self.answer(liked)
                html = response.content.decode()
                h1 = html[html.index('<h1 class="giant'):html.index("</h1>")]
                self.assertEqual(re.findall(r'<span class="fill c--\w+">([^<]+)</span>', h1), names)
                self.assertEqual(set(response.context["top_codes"]), liked)
                # «Сильнее всего» в группах типов — ровно те, что в заголовке, и только они залиты
                strong = re.search(r'<dt>Сильнее всего</dt><dd>(.*?)</dd>', html).group(1)
                self.assertEqual(set(re.findall(r'<span class="fill c--(\w+) is-on">', strong)), liked)
                groups = html[html.index('class="type-groups"'):html.index("</dl>")]
                self.assertEqual(set(re.findall(r'<span class="fill c--(\w+) is-on">', groups)), liked)


class GuestTests(ViewsTestCase):
    def test_guest_interests_in_session(self):
        self.take_quiz("artistic")
        self.save(["media", "physics"], city="Казань")
        self.assertEqual(self.client.session[INTERESTS_SESSION_KEY], {
            "design": {"state": "off", "source": "manual"},
            "media": {"state": "on", "source": "quiz"},
            "philology": {"state": "off", "source": "manual"},
            "physics": {"state": "on", "source": "manual"},
        })
        self.assertFalse(UserInterest.objects.exists())
        self.assertEqual(self.client.get(reverse("podbor")).context["selected_areas"], ["media", "physics"])

    def test_6_guest_link_does_not_change_session(self):
        self.save(["physics"])
        self.client.get(reverse("podbor") + "?areas=medicine")
        self.assertEqual(list(self.client.session[INTERESTS_SESSION_KEY]), ["physics"])

    def test_guest_reset(self):
        self.take_quiz("artistic")
        self.save(["physics"], city="Казань")
        self.client.post(reverse("interests_reset"))
        self.assertEqual(set(self.client.session[INTERESTS_SESSION_KEY]), {"design", "media", "philology"})
        self.assertEqual(self.client.session[PREFS_SESSION_KEY]["city"], "")

    def test_guest_all_areas_moves_on_login(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        UserStore(user).set("design", "on", "manual")
        UserStore(user).set("law", "off", "manual")
        UserStore(user).set_prefs(city="Томск")
        self.take_quiz("artistic")
        self.save([])  # гость снял всё, город не выбирал → в форме «Любой город»

        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})
        self.assertEqual(self.interests(user), {})  # записи пользователя удалены, тест гостя не применён
        prefs = UserPrefs.objects.get(user=user)
        self.assertTrue(prefs.all_areas)
        self.assertEqual(prefs.city, "")  # гость сохранял форму — город тоже его

    def test_guest_quiz_after_clearing_wins(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        self.save([])
        self.take_quiz("artistic")  # после «снять всё» прошёл тест — режим выключен
        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})
        self.assertEqual(set(self.interests(user)), {"design", "media", "philology"})
        self.assertFalse(UserPrefs.objects.get(user=user).all_areas)

    def test_login_guest_took_quiz(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        UserStore(user).set("physics", "on", "manual")
        UserStore(user).set("law", "off", "manual")
        UserStore(user).set_prefs(city="Томск")
        UserStore(user).set("it", "on", "quiz")  # отметка прошлого теста пользователя
        self.take_quiz("artistic")  # форму подбора гость не трогал
        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})
        # Тест гостя заменяет отметки теста пользователя, ручные остаются; город не тронут
        self.assertEqual(self.interests(user), {
            "design": ("on", "quiz"), "media": ("on", "quiz"), "philology": ("on", "quiz"),
            "physics": ("on", "manual"), "law": ("off", "manual"),
        })
        self.assertEqual(UserPrefs.objects.get(user=user).city, "Томск")

    def test_login_guest_changed_chips(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        UserStore(user).set("design", "on", "quiz")
        UserStore(user).set("law", "off", "manual")
        self.save(["physics", "medicine"])  # гость без теста отметил две области
        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})
        self.assertEqual(self.interests(user), {
            "physics": ("on", "manual"), "medicine": ("on", "manual"),
            "law": ("off", "manual"),  # ручная запись пользователя осталась, отметка теста ушла
        })
        self.assertFalse(UserPrefs.objects.get(user=user).all_areas)

    def test_login_guest_quiz_keeps_manual_on_turns_off_on(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        UserStore(user).set("design", "on", "manual")
        UserStore(user).set("media", "off", "manual")
        self.take_quiz("artistic")  # тест гостя: дизайн, медиа, филология — on / quiz
        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})
        self.assertEqual(self.interests(user), {
            "design": ("on", "manual"),  # ручная on — как есть
            "media": ("on", "quiz"),     # ручная off у области из теста гостя — включается
            "philology": ("on", "quiz"),
        })

    def test_login_guest_touched_nothing(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        UserStore(user).set("design", "on", "quiz")
        UserStore(user).set("law", "off", "manual")
        UserStore(user).set_all_areas(False)
        UserStore(user).set_prefs(city="Томск")
        self.client.get(reverse("podbor"))  # гость только смотрел
        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})
        self.assertEqual(self.interests(user), {"design": ("on", "quiz"), "law": ("off", "manual")})
        self.assertEqual(UserPrefs.objects.get(user=user).city, "Томск")

    def test_7_guest_logs_in(self):
        user = User.objects.create_user(email="a@a.ru", password=PASSWORD)
        UserStore(user).set("design", "on", "manual")  # было в профиле раньше
        self.take_quiz("artistic")
        self.save(["media", "physics"], city="Казань")  # сняла дизайн и филологию, добавила физику

        self.client.post(reverse("login"), {"username": "a@a.ru", "password": PASSWORD})

        # Интересы — ровно как у гостя в сессии: старый ручной дизайн пользователя заменён
        self.assertEqual(self.interests(user), {
            "design": ("off", "manual"), "media": ("on", "quiz"), "philology": ("off", "manual"),
            "physics": ("on", "manual"),
        })
        self.assertEqual(UserPrefs.objects.get(user=user).city, "Казань")
        self.assertNotIn(INTERESTS_SESSION_KEY, self.client.session)
        self.assertNotIn(PREFS_SESSION_KEY, self.client.session)

    def test_register_moves_quiz_interests(self):
        self.take_quiz("investigative")
        self.client.post(reverse("register"), {
            "email": "new@a.ru", "name": "Аня", "password1": PASSWORD, "password2": PASSWORD, "consent": "on",
        })
        # Аккаунт создаётся только после кода из письма (в тестах письма лежат в mail.outbox)
        code = re.search(r"\d{6}", mail.outbox[-1].subject).group()
        self.client.post(reverse("register_confirm"), {"code": code})
        user = User.objects.get(email="new@a.ru")
        # Первые четыре области Исследователя по названию; IT теперь тоже Исследователь (PROMPT 8)
        self.assertEqual(set(self.interests(user)), {"biology", "medicine", "it", "physics"})


class BackfillTests(ViewsTestCase):
    def test_backfill_once(self):
        from apps.quiz.models import QuizResult
        from apps.quiz.testing import make_quiz_result

        old = User.objects.create_user(email="old@a.ru", password=PASSWORD)
        make_quiz_result(old, ["artistic"], ["design", "media", "philology"])
        has_own = User.objects.create_user(email="own@a.ru", password=PASSWORD)
        make_quiz_result(has_own, ["investigative"], ["physics", "chemistry"])
        # Только старый тест (версия 1) — пропускается: считается, что теста нет (план адаптивного теста, 7.3)
        only_old = User.objects.create_user(email="v1@a.ru", password=PASSWORD)
        QuizResult.objects.create(user=only_old, version=1, scores={"artistic": 88, "realistic": 62})
        UserStore(has_own).set("law", "on", "manual")  # уже есть свои интересы — не трогаем
        User.objects.create_user(email="noquiz@a.ru", password=PASSWORD)

        out = StringIO()
        call_command("recs_backfill", stdout=out)
        self.assertIn("old@a.ru: design, media, philology", out.getvalue())
        self.assertIn("пользователям: 1", out.getvalue())
        self.assertEqual(set(self.interests(old)), {"design", "media", "philology"})
        self.assertEqual(self.interests(has_own), {"law": ("on", "manual")})
        self.assertEqual(self.interests(only_old), {})
        self.assertNotIn("v1@a.ru", out.getvalue())

        before = list(UserInterest.objects.values_list("id", "updated_at"))
        out = StringIO()
        call_command("recs_backfill", stdout=out)  # повторный запуск
        self.assertIn("пользователям: 0", out.getvalue())
        self.assertEqual(list(UserInterest.objects.values_list("id", "updated_at")), before)
