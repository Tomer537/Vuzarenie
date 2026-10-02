"""Подбор на профиле: порядок внутри групп, interest_match, причины (этап 4)."""
from django.urls import reverse

from apps.accounts.models import User
from apps.podbor import services as podbor_services
from apps.podbor.models import SavedProgram
from apps.recs.scoring import annotate
from apps.recs.store import UserStore

from .test_scoring import DREAM, EXAMS, SAFE, ScoringTestCase


class PodborOrderTests(ScoringTestCase):
    def names(self, items):
        return [i["program"].name for i in items]

    def test_inside_group_by_profile(self):
        # Обе надёжные; физика отмечена, экономика нет, но у экономики запас больше
        self.program(self.a, self.econ, "Экономика +20", SAFE)
        self.program(self.b, self.phys, "Физика +15", SAFE + 5)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        safe = podbor_services.podbor(p)["groups"][0]["items"]
        self.assertEqual(self.names(safe), ["Физика +15", "Экономика +20"])
        self.assertEqual([i["interest_match"] for i in safe], [True, False])

    def test_liked_and_saved_direction_raise_inside_group(self):
        saved = self.program(self.a, self.cs, "Информатика А", DREAM)
        self.program(self.b, self.cs, "Информатика Б")      # то же направление, что в списке
        self.program(self.b, self.se, "Программная инженерия Б")
        self.program(self.a, self.design, "Дизайн А")         # вуз в избранном
        self.program(self.b, self.design, "Дизайн Б")
        p = self.profile(saved=[saved], liked=[self.a])
        unknown = self.names(podbor_services.podbor(p)["unknown"])
        self.assertLess(unknown.index("Информатика Б"), unknown.index("Программная инженерия Б"))
        self.assertLess(unknown.index("Дизайн А"), unknown.index("Дизайн Б"))

    def test_reasons_from_profile_first(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        p = self.profile(interests={"physics": ("on", "quiz")}, exams=EXAMS)
        item = podbor_services.podbor(p)["groups"][0]["items"][0]
        self.assertEqual(item["notes"][0], "По тесту: исследователь")
        self.assertFalse(any("совпадает с интересами" in r for r in item["reasons"]))
        self.assertTrue(any("против проходного" in r for r in item["reasons"]))  # строки о шансах на месте

    def test_annotate_twice_does_not_double_reasons(self):
        self.program(self.a, self.phys, "Физика", SAFE)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        item = podbor_services.podbor(p)["groups"][0]["items"][0]
        notes = list(item["notes"])
        annotate(item, p)
        self.assertEqual(item["notes"], notes)


class PodborViewTests(ScoringTestCase):
    def test_chips_from_profile_and_saved_list_reasons(self):
        program = self.program(self.a, self.phys, "Физика", SAFE)
        self.program(self.b, self.design, "Дизайн")
        user = User.objects.create_user(email="u@example.com", password="pass12345!")
        store = UserStore(user)
        store.set("physics", "on", "manual")
        store.set("design", "off", "manual")
        SavedProgram.objects.create(user=user, program=program)
        self.client.force_login(user)

        response = self.client.get(reverse("podbor"))
        self.assertEqual(response.context["selected_areas"], ["physics"])  # исключённый дизайн не отмечен

        saved = self.client.get(reverse("profile")).context["saved"]
        self.assertEqual(saved[0]["notes"][0], "Отмечено вами")
        self.assertTrue(saved[0]["interest_match"])
