"""Лента «Вузы» и главная на профиле (этап 5). Номера сценариев — из плана, 12.1."""
from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.catalog.models import University
from apps.podbor.models import SavedProgram
from apps.recs.store import UserStore

from .test_scoring import SAFE, ScoringTestCase


class PagesTestCase(ScoringTestCase):
    def login(self, interests=None):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        for code, (state, source) in (interests or {}).items():
            UserStore(user).set(code, state, source)
        self.client.force_login(user)
        return user

    def slugs(self, universities):
        return [u.slug for u in universities]


class FeedTests(PagesTestCase):
    def test_guest_without_signals(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.econ, "Экономика", SAFE)
        response = self.client.get(reverse("feed"))
        # Без сигналов: больше программ с проходными — выше; витрина — единственная с проходными
        self.assertEqual(self.slugs(response.context["universities"]), ["b", "a"])
        self.assertEqual(response.context["featured"]["program"].name, "Экономика")
        self.assertContains(response, "После теста покажем выше")
        self.assertNotContains(response, "Подобрано по вашим интересам и баллам")

    def test_15_order_by_university_score(self):
        small = University.objects.create(name="Я маленький", slug="small", city="Томск")
        for n in range(3):
            self.program(small, self.phys, f"Физика {n}")
        self.program(self.b, self.phys, "Физика Б")
        for n in range(5):
            self.program(self.b, self.econ, f"Экономика {n}")
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("feed"))
        self.assertEqual(self.slugs(response.context["universities"])[:2], ["small", "b"])
        self.assertContains(response, "Подобрано по вашим интересам и баллам.")
        self.assertFalse(response.context["personalized"])  # теста нет — полос «Ваш результат» нет

    def test_featured_university_first(self):
        # Лучший вуз по счёту — А (две отмеченные физики), но проходные есть только у программы Б
        self.program(self.a, self.phys, "Физика А1")
        self.program(self.a, self.phys, "Физика А2")
        self.program(self.b, self.phys, "Физика Б", SAFE)
        self.login({"physics": ("on", "manual")})
        response = self.client.get(reverse("feed"))
        self.assertEqual(response.context["featured"]["program"].name, "Физика Б")
        self.assertEqual(self.slugs(response.context["universities"]), ["b", "a"])

    def test_featured_never_without_passing(self):
        self.program(self.a, self.phys, "Физика")
        self.login({"physics": ("on", "manual")})
        self.assertIsNone(self.client.get(reverse("feed")).context["featured"])

    def test_13_excluded_area_present_at_bottom(self):
        design_uni = University.objects.create(name="В дизайна", slug="design", city="Москва")
        self.program(design_uni, self.design, "Дизайн", SAFE)
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.econ, "Экономика")
        self.login({"design": ("off", "manual"), "physics": ("on", "manual")})
        context = self.client.get(reverse("feed")).context
        self.assertEqual(self.slugs(context["universities"])[-1], "design")
        # Единственная программа с проходными — из исключённой области: витрины нет
        self.assertIsNone(context["featured"])

    def test_20_no_query_per_program(self):
        """Число запросов ленты не зависит от числа программ и вузов.

        Предел 18 у вошедшего: сессия и пользователь (2); профиль — тест, баллы, области, типы,
        «Мой список», лайки, программы лайкнутых вузов, интересы, предпочтения (9); все программы
        с проходными, предметами и их названиями (4); вузы со счётчиками (1); направления программ
        для меток областей (1); фигуры (1). Тест и области страница берёт из профиля, второй раз не читает.
        """
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.econ, "Экономика")
        user = self.login({"physics": ("on", "manual")})
        SavedProgram.objects.create(user=user, program=program)
        Favorite.objects.create(user=user, university=self.b)
        with self.assertNumQueries(18):
            self.client.get(reverse("feed"))

        for n in range(10):
            uni = University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск")
            for k in range(5):
                self.program(uni, self.design, f"Дизайн {k}", SAFE + k)
        with self.assertNumQueries(18):
            self.client.get(reverse("feed"))


class HomeTests(PagesTestCase):
    def test_showcase_and_more_universities(self):
        extra = [University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Томск") for n in range(6)]
        for u in extra:
            self.program(u, self.econ, "Экономика")
        self.program(self.b, self.phys, "Физика Б", SAFE)
        self.login({"economics": ("on", "manual")})
        context = self.client.get(reverse("home")).context
        universities = context["universities"]
        self.assertEqual(context["featured"]["program"].name, "Физика Б")
        self.assertEqual(universities[0].slug, "b")         # вуз витрины — выделенная карточка
        self.assertEqual(len(universities), 6)              # и пять в «Ещё вузы»
        self.assertNotIn("b", self.slugs(universities[1:]))  # без вуза из витрины

    def test_areas_my_interests_first(self):
        for n in range(3):
            self.program(self.a, self.econ, f"Экономика {n}")
        self.program(self.a, self.phys, "Физика")
        self.program(self.a, self.design, "Дизайн")
        guest = [a["code"] for a in self.client.get(reverse("home")).context["areas"]]
        self.assertEqual(guest[0], "economics")  # больше программ — выше

        self.login({"design": ("on", "quiz"), "physics": ("on", "manual")})
        areas = [a["code"] for a in self.client.get(reverse("home")).context["areas"]]
        self.assertEqual(areas, ["physics", "design", "economics"])  # физика 1.0, дизайн 0.7, остальные
