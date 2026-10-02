"""Страница вуза и профиль на профиле интересов (этап 6). Номера сценариев — из плана, 12.1."""
from django.urls import reverse

from apps.accounts.models import Favorite, User
from apps.podbor import services as podbor_services
from apps.podbor.models import SavedProgram
from apps.recs.store import UserStore

from .test_scoring import DREAM, EXAMS, LOW, REAL, SAFE, ScoringTestCase


class ProfilePagesTestCase(ScoringTestCase):
    def login(self, interests=None, exams=None, saved=(), liked=()):
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        for code, (state, source) in (interests or {}).items():
            UserStore(user).set(code, state, source)
        if exams:
            podbor_services.save_user_exams(user, exams["scores"])
        for program in saved:
            SavedProgram.objects.create(user=user, program=program)
        for university in liked:
            Favorite.objects.create(user=user, university=university)
        self.client.force_login(user)
        return user

    def names(self, programs):
        return [p.name for p in programs]


class UniversityPageTests(ProfilePagesTestCase):
    def test_programs_by_score_excluded_at_bottom(self):
        self.program(self.a, self.design, "Дизайн", SAFE)
        self.program(self.a, self.econ, "Экономика")
        self.program(self.a, self.phys, "Физика")
        self.login({"physics": ("on", "manual"), "design": ("off", "manual")})
        context = self.client.get(reverse("university_detail", args=["a"])).context
        # 13: исключённый дизайн внизу, но на странице есть
        self.assertEqual(self.names(context["programs"]), ["Физика", "Экономика", "Дизайн"])
        self.assertIsNotNone(context["programs"][0].chart)  # график для вкладки «Баллы» на месте
        self.assertIsNone(context["featured"])  # единственная с проходными — исключённая

    def test_featured_best_with_passing(self):
        self.program(self.a, self.phys, "Физика без данных")
        self.program(self.a, self.phys, "Физика реально", REAL)
        self.program(self.a, self.econ, "Экономика надёжно", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS)
        context = self.client.get(reverse("university_detail", args=["a"])).context
        self.assertEqual(context["featured"]["program"].name, "Физика реально")


class SavedListTests(ProfilePagesTestCase):
    def test_order_group_then_match(self):
        dream_phys = self.program(self.a, self.phys, "Физика мечта", DREAM)
        safe_econ = self.program(self.a, self.econ, "Экономика надёжно", SAFE)
        safe_phys = self.program(self.b, self.phys, "Физика надёжно", SAFE)
        low = self.program(self.b, self.design, "Дизайн низко", LOW)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[low, dream_phys, safe_econ, safe_phys])
        saved = self.client.get(reverse("profile")).context["saved"]
        self.assertEqual([i["program"].name for i in saved], [
            "Физика надёжно", "Экономика надёжно", "Физика мечта", "Дизайн низко",
        ])

    def test_main_interest_hint(self):
        econ = self.program(self.a, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, saved=[econ])
        hints = self.client.get(reverse("profile")).context["saved_summary"]["hints"]
        self.assertIn("Нет программ по вашему главному интересу: Физика и энергетика", hints)

    def test_no_hint_when_main_interest_in_list(self):
        phys = self.program(self.a, self.phys, "Физика", SAFE)
        self.login({"physics": ("on", "manual")}, saved=[phys])
        hints = self.client.get(reverse("profile")).context["saved_summary"]["hints"]
        self.assertFalse(any("главному интересу" in h for h in hints))


class FavoriteUniversitiesTests(ProfilePagesTestCase):
    def test_19_order_and_stats_line(self):
        saved = self.program(self.a, self.phys, "Физика 1", SAFE)
        self.program(self.a, self.phys, "Физика 2", DREAM)
        self.program(self.b, self.econ, "Экономика", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[saved], liked=[self.b, self.a])
        response = self.client.get(reverse("profile"))
        universities = response.context["universities"]
        self.assertEqual([u.slug for u in universities], ["a", "b"])  # А по счёту выше, хоть лайкнут позже
        self.assertEqual(universities[0].recs_stats, {"in_list": 1, "suitable": 2})
        self.assertEqual(universities[1].recs_stats, {"in_list": 0, "suitable": 0})
        self.assertContains(response, 'В списке: <span class="num">1</span> программа · подходящих: <span class="num">2</span>')
        self.assertContains(response, 'В списке: <span class="num">0</span> программ · подходящих: <span class="num">0</span>')

    def test_feed_card_has_no_stats_line(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.phys, "Физика")
        self.login(liked=[self.a])
        self.assertNotContains(self.client.get(reverse("feed")), "В списке:")


class PerspectiveBlockTests(ProfilePagesTestCase):
    def setUp(self):
        self.saved = self.program(self.a, self.phys, "Физика А", SAFE)
        self.program(self.b, self.applied, "Прикладная физика Б", DREAM)

    def test_16_look(self):
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[self.saved])
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "look")
        self.assertEqual(response.context["promising"], self.applied)
        self.assertContains(response, "Стоит посмотреть")
        self.assertContains(response, "Прикладная физика Б")
        self.assertContains(response, "Мечта, -10")

    def test_17_confirm(self):
        other = self.program(self.b, self.applied, "Прикладная физика Б2", SAFE)
        self.login({"physics": ("on", "manual")}, exams=EXAMS, saved=[self.saved, other])
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "confirm")
        self.assertContains(response, "Уже в вашем списке")

    def test_18_empty(self):
        self.login(exams=EXAMS)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "empty")
        self.assertContains(response, "Пройдите тест или отметьте интересы в подборе.")
        self.assertContains(response, f'href="{reverse("podbor")}" class="btn btn--text">Отметить интересы')

    def test_none(self):
        self.login({"law": ("on", "manual")})  # программ по праву в базе нет
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.context["promising_mode"], "none")
        self.assertContains(response, "В нашей базе пока нет программ по подходящим направлениям.")
