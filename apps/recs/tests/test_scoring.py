"""Профиль и счёт программ и вузов. Номера сценариев — из плана, 12.1."""
from datetime import date

from django.contrib.sessions.backends.db import SessionStore as DjangoSession
from django.test import TestCase

from apps.catalog.models import Direction, Program, University
from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.quiz.models import InterestType
from apps.recs import weights
from apps.recs.profile import UserContext, build_profile
from apps.recs.scoring import (
    chance_factor, evaluate_programs, featured, perspective, rank_universities, reasons_for, university_stats,
)
from apps.recs.store import SessionStore
from apps.scores.models import PassingScore, ProgramSubject, Subject

# Русский 80 + математика 80 = 160. Проходной 140 → +20 надёжно, 155 → +5 реально,
# 170 → −10 мечта, 190 → −30 не хватает много.
EXAMS = {"scores": {"russian": 80, "math": 80}, "bonus": 0, "is_estimate": True}
SAFE, REAL, DREAM, LOW = 140, 155, 170, 190


class ScoringTestCase(TestCase):
    fixtures = ["quiz", "subjects"]

    @classmethod
    def setUpTestData(cls):
        cls.subjects = {s.code: s for s in Subject.objects.all()}
        cls.a = University.objects.create(name="А университет", slug="a", city="Долгопрудный")
        cls.b = University.objects.create(name="Б университет", slug="b", city="Москва")
        cls.phys = Direction.objects.create(code="03.03.02", name="Физика")
        cls.applied = Direction.objects.create(code="03.03.01", name="Прикладные математика и физика")
        cls.cs = Direction.objects.create(code="09.03.01", name="Информатика")
        cls.se = Direction.objects.create(code="09.03.04", name="Программная инженерия")
        cls.design = Direction.objects.create(code="54.03.01", name="Дизайн")
        cls.econ = Direction.objects.create(code="38.03.01", name="Экономика")

    @classmethod
    def program(cls, university, direction, name, passing=None):
        """Программа; passing — проходной 2025 (бюджет), тогда же предметы русский и математика."""
        program = Program.objects.create(university=university, direction=direction, name=name)
        if passing is not None:
            for code in ("russian", "math"):
                ProgramSubject.objects.create(program=program, subject=cls.subjects[code])
            PassingScore.objects.create(
                program=program, year=2025, place_type="budget", score=passing,
                source_url="https://example.com", checked_at=date(2026, 9, 30),
            )
        return program

    def profile(self, interests=None, type_scores=None, exams=None, saved=(), liked=(), city="", all_areas=False):
        store = SessionStore(DjangoSession())
        for code, (state, source) in (interests or {}).items():
            store.set(code, state, source)
        if city:
            store.set_prefs(city=city)
        if all_areas:
            store.set_all_areas(True)
        context = UserContext(
            type_scores=type_scores,
            exams=exams or podbor_services.empty_exams(),
            saved=[{
                "program_id": p.id, "direction_id": p.direction_id, "direction_code": p.direction.code,
                "university_id": p.university_id, "university_name": p.university.name,
            } for p in saved],
            liked={u.id: list(u.programs.values_list("direction__code", flat=True)) for u in liked},
            areas=quiz_services.all_areas(),
            type_names=dict(InterestType.objects.values_list("code", "name")),
        )
        return build_profile(store, context)

    def items(self, profile):
        return evaluate_programs(profile)

    def names(self, items):
        return [i["program"].name for i in items]


class ProfileTests(ScoringTestCase):
    def test_weights_from_interests_and_quiz(self):
        quiz = {"artistic": 88, "realistic": 62, "social": 62, "conventional": 62, "enterprising": 62, "investigative": 50}
        p = self.profile(
            interests={"design": ("on", "quiz"), "physics": ("on", "manual"), "media": ("off", "manual")},
            type_scores=quiz,
        )
        self.assertAlmostEqual(p.areas["design"].weight, 1 - 0.3 * 0.5)  # тест 0.7 + сигнал типа 0.5 × 1.0
        self.assertEqual(p.areas["physics"].weight, 1.0)
        self.assertEqual(p.areas["media"].weight, 0.0)
        self.assertAlmostEqual(p.areas["philology"].weight, 0.5)  # чипа нет, только сигнал типа
        self.assertEqual(p.areas["law"].weight, 0.0)
        self.assertEqual(p.excluded, {"media"})
        self.assertEqual(p.areas["design"].reasons, ["По тесту: творец"])
        self.assertEqual(p.areas["physics"].reasons, ["Отмечено вами"])
        self.assertEqual(p.strong_types, ["artistic"])

    def test_9_three_saved_physics(self):
        saved = [self.program(self.a, self.phys, f"Физика {n}") for n in range(3)]
        p = self.profile(saved=saved)
        self.assertGreaterEqual(p.areas["physics"].weight, 0.65)

    def test_liked_universities_capped(self):
        unis = [University.objects.create(name=f"Вуз {n}", slug=f"u{n}", city="Казань") for n in range(6)]
        for u in unis:
            self.program(u, self.econ, "Экономика")
        p = self.profile(liked=unis)
        self.assertAlmostEqual(p.areas["economics"].weight, 1 - (1 - weights.CONTRIB_LIKED_UNIVERSITY) ** 4)

    def test_signals_flags(self):
        self.assertFalse(self.profile().has_signals)
        only_exams = self.profile(exams=EXAMS)
        self.assertTrue(only_exams.has_signals)
        self.assertFalse(only_exams.has_interest_signals)


class ProgramScoreTests(ScoringTestCase):
    def test_8_no_signals_order_by_chance(self):
        self.program(self.a, self.design, "Дизайн мечта", DREAM)
        self.program(self.a, self.econ, "Экономика надёжно", SAFE)
        self.program(self.b, self.phys, "Физика реально", REAL)
        self.program(self.b, self.cs, "Информатика без данных")
        items = self.items(self.profile(exams=EXAMS))
        self.assertTrue(all(i["match"] == 0 for i in items))
        self.assertEqual(self.names(items), [
            "Экономика надёжно", "Физика реально", "Дизайн мечта", "Информатика без данных",
        ])

    def test_10_same_direction_in_other_university(self):
        saved = self.program(self.a, self.cs, "Информатика А")
        self.program(self.b, self.se, "Программная инженерия Б")
        self.program(self.b, self.cs, "Информатика Б")
        items = self.items(self.profile(saved=[saved]))
        names = self.names(items)
        self.assertLess(names.index("Информатика Б"), names.index("Программная инженерия Б"))

    def test_11_liked_university_first(self):
        self.program(self.a, self.phys, "Физика А")
        self.program(self.b, self.phys, "Физика Б")
        items = self.items(self.profile(liked=[self.b]))
        self.assertEqual(self.names(items)[:2], ["Физика Б", "Физика А"])

    def test_12_interesting_but_far_below_safe(self):
        self.program(self.a, self.phys, "Физика, не хватает 30", LOW)
        self.program(self.a, self.cs, "Информатика надёжно", SAFE)
        p = self.profile(interests={"physics": ("on", "manual"), "it": ("on", "quiz")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["Информатика надёжно", "Физика, не хватает 30"])

    def test_13_excluded_area_at_bottom_but_present(self):
        self.program(self.a, self.design, "Дизайн надёжно", SAFE)
        self.program(self.b, self.econ, "Экономика без данных")
        self.program(self.b, self.phys, "Физика без данных")
        p = self.profile(interests={"design": ("off", "manual")}, exams=EXAMS, liked=[self.a])
        items = self.items(p)
        self.assertEqual(self.names(items)[-1], "Дизайн надёжно")
        self.assertEqual(reasons_for(items[-1], p), ["Вы исключили эту область"])
        # Вуз, где только исключённая область, — последний, но в списке
        self.assertEqual(rank_universities([self.a, self.b], items, p), [self.b, self.a])

    def test_14_no_exams_factor_one(self):
        self.program(self.a, self.design, "Дизайн", DREAM)
        self.program(self.b, self.phys, "Физика", LOW)
        items = self.items(self.profile(interests={"physics": ("on", "manual")}))
        self.assertTrue(all(chance_factor(i, self.profile()) == 1.0 for i in items))
        self.assertEqual(self.names(items), ["Физика", "Дизайн"])

    def test_city_hint(self):
        self.program(self.a, self.phys, "Физика А")
        self.program(self.b, self.phys, "Физика Б")
        items = self.items(self.profile(city="Москва"))
        self.assertEqual(self.names(items)[0], "Физика Б")

    def test_reasons(self):
        saved = self.program(self.a, self.cs, "Информатика А")
        self.program(self.b, self.cs, "Информатика Б")
        p = self.profile(interests={"it": ("on", "manual")}, saved=[saved], liked=[self.b])
        item = next(i for i in self.items(p) if i["program"].name == "Информатика Б")
        # Не больше двух: «Вуз в избранном» не влезает
        self.assertEqual(reasons_for(item, p), ["Отмечено вами", "Похоже на сохранённое: 09.03.01 в А университет"])

    def test_featured_only_with_passing(self):
        self.program(self.a, self.phys, "Физика без данных")
        self.assertIsNone(featured(self.items(self.profile(interests={"physics": ("on", "manual")}))))
        self.program(self.b, self.econ, "Экономика с проходным", SAFE)
        best = featured(self.items(self.profile(interests={"physics": ("on", "manual")})))
        self.assertEqual(best["program"].name, "Экономика с проходным")


class UniversityTests(ScoringTestCase):
    def test_15_small_focused_above_big(self):
        small = University.objects.create(name="Я маленький", slug="small", city="Томск")
        for n in range(3):
            self.program(small, self.phys, f"Физика {n}")
        self.program(self.b, self.phys, "Физика Б")
        for n in range(5):
            self.program(self.b, self.econ, f"Экономика {n}")
        p = self.profile(interests={"physics": ("on", "manual")})
        self.assertEqual(rank_universities([self.b, small], self.items(p), p), [small, self.b])

    def test_no_signals_by_programs_with_passing(self):
        self.program(self.a, self.phys, "Физика")
        self.program(self.b, self.phys, "Физика", SAFE)
        p = self.profile()
        self.assertEqual(rank_universities([self.a, self.b], self.items(p), p), [self.b, self.a])

    def test_19_university_stats(self):
        saved = self.program(self.a, self.phys, "Физика 1", SAFE)
        self.program(self.a, self.phys, "Физика 2", DREAM)
        self.program(self.a, self.phys, "Физика 3", LOW)      # не хуже мечты — нет
        self.program(self.a, self.econ, "Экономика", SAFE)    # не по интересам
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS, saved=[saved], liked=[self.a])
        self.assertEqual(university_stats(self.a, self.items(p), p), {"in_list": 1, "suitable": 2})


class PerspectiveTests(ScoringTestCase):
    def setUp(self):
        self.saved = self.program(self.a, self.phys, "Физика А", SAFE)
        self.program(self.b, self.applied, "Прикладная физика Б", DREAM)
        self.program(self.b, self.design, "Дизайн Б", SAFE)

    def test_16_best_already_saved_shows_next(self):
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS, saved=[self.saved])
        result = perspective(self.items(p), p)
        self.assertEqual(result["mode"], "look")
        self.assertEqual(result["direction"], self.applied)
        self.assertEqual(result["reasons"], ["Отмечено вами", "В вашем списке 1 программа этой области", "Мечта, -10"])

    def test_17_everything_saved(self):
        other = Program.objects.get(name="Прикладная физика Б")
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS, saved=[self.saved, other])
        result = perspective(self.items(p), p)
        self.assertEqual(result["mode"], "confirm")
        self.assertEqual(result["direction"], self.phys)

    def test_unsure_persona_empty(self):
        # Персонаж «Не знаю»: плоский тест, без интересов, списка и лайков — совета нет
        unsure = {"realistic": 68, "investigative": 66, "artistic": 65, "social": 64, "enterprising": 63, "conventional": 62}
        p = self.profile(type_scores=unsure, exams=EXAMS)
        self.assertEqual(perspective(self.items(p), p)["mode"], "empty")

    def test_no_visible_reason_empty(self):
        # Организатор 70 при медиане 60 и разбросе 40: сигнал 0.25 — вес математике есть, причины нет
        math = Direction.objects.create(code="01.03.02", name="Прикладная математика и информатика")
        self.program(self.b, math, "Математика Б", SAFE)
        weak = {"realistic": 100, "conventional": 70, "artistic": 60, "social": 60, "enterprising": 50, "investigative": 50}
        p = self.profile(interests={"law": ("on", "manual")}, type_scores=weak, exams=EXAMS)
        self.assertGreater(p.areas["math"].weight, 0)
        result = perspective(self.items(p), p)
        self.assertNotEqual(result["direction"], math)
        self.assertTrue(result["mode"] == "empty" or result["reasons"])

    def test_18_no_signals(self):
        p = self.profile(exams=EXAMS)  # баллы — не сигнал интереса
        self.assertEqual(perspective(self.items(p), p)["mode"], "empty")

    def test_excluded_and_zero_weight_areas_skipped(self):
        p = self.profile(interests={"physics": ("on", "manual"), "design": ("off", "manual")})
        result = perspective(self.items(p), p)
        self.assertIn(result["direction"], [self.phys, self.applied])

    def test_liked_university_within_10_percent(self):
        # Б (Москва, совпадает город): (0.1 + 1 + 0.1) × 1.0 = 1.2 — лучшая.
        # В (лайк): (0.1 + 1 + 0.15) × 0.9 = 1.125 — отстаёт на 6%, показываем её.
        liked = University.objects.create(name="В любимый", slug="liked", city="Казань")
        self.program(self.b, self.cs, "Информатика Б", SAFE)
        self.program(liked, self.cs, "Информатика В", REAL)
        p = self.profile(interests={"it": ("on", "manual")}, exams=EXAMS, liked=[liked], city="Москва")
        result = perspective(self.items(p), p)
        self.assertEqual(result["direction"], self.cs)
        self.assertEqual(result["item"]["program"].name, "Информатика В")
        self.assertEqual(result["reasons"], ["Отмечено вами", "Реально, +5", "Вуз в избранном"])

    def test_liked_university_too_far_behind(self):
        # В (лайк, мечта): 1.25 × 0.65 = 0.81 — отстаёт от 1.2 больше чем на 10%
        liked = University.objects.create(name="В любимый", slug="liked", city="Казань")
        self.program(self.b, self.cs, "Информатика Б", SAFE)
        self.program(liked, self.cs, "Информатика В", DREAM)
        p = self.profile(interests={"it": ("on", "manual")}, exams=EXAMS, liked=[liked], city="Москва")
        self.assertEqual(perspective(self.items(p), p)["item"]["program"].name, "Информатика Б")


class PerspectiveReasonsTests(ScoringTestCase):
    def test_raised_by_saved_programs_has_reason(self):
        # Как у preview@: IT поднято только сохранёнными программами — причина видна и в перспективном
        saved = [self.program(self.a, self.cs, "Информатика А", SAFE), self.program(self.a, self.se, "ПИ А", SAFE)]
        applied_it = Direction.objects.create(code="09.03.03", name="Прикладная информатика")
        self.program(self.b, applied_it, "Прикладная информатика Б", SAFE)
        p = self.profile(saved=saved, exams=EXAMS)
        result = perspective(self.items(p), p)
        self.assertEqual(result["direction"], applied_it)
        self.assertEqual(result["reasons"], ["В вашем списке 2 программы этой области", "Надёжно, +20"])


class ReasonsPrincipleTests(ScoringTestCase):
    """План, 7: у программы с interest_match = True есть хотя бы одна причина из профиля."""

    # Повторный тест Глеба: четыре типа в пределах 15 — тест ничего не различает, сигнал 0 у всех
    FLAT = {"artistic": 100, "conventional": 100, "social": 88, "investigative": 88, "realistic": 75, "enterprising": 62}
    # Практик сильный; Организатор 84 не проходит порог 85, но сигнал (84 − 60) / 40 = 0.6
    SIGNAL = {"realistic": 100, "conventional": 84, "artistic": 60, "social": 60, "enterprising": 50, "investigative": 50}

    def setUp(self):
        self.applied_it = Direction.objects.create(code="09.03.03", name="Прикладная информатика")
        self.math = Direction.objects.create(code="01.03.02", name="Прикладная математика и информатика")
        self.cs_a = self.program(self.a, self.cs, "Информатика А", SAFE)
        self.se_a = self.program(self.a, self.se, "Программная инженерия А", REAL)
        self.program(self.b, self.applied_it, "Прикладная информатика Б", SAFE)
        self.program(self.b, self.cs, "Информатика Б")
        self.program(self.b, self.math, "Математика Б", DREAM)
        self.program(self.b, self.design, "Дизайн Б")
        self.program(self.a, self.phys, "Физика А", LOW)
        self.program(self.b, self.econ, "Экономика Б", SAFE)

    def item(self, profile, name):
        return next(i for i in self.items(profile) if i["program"].name == name)

    def test_it_only_from_saved_and_likes(self):
        # Как у preview@: IT не отмечено и не из теста, вес — от двух сохранённых программ и лайка
        p = self.profile(saved=[self.cs_a, self.se_a], liked=[self.a])
        item = self.item(p, "Прикладная информатика Б")
        self.assertTrue(item["interest_match"])
        self.assertEqual(reasons_for(item, p), ["В вашем списке 2 программы этой области"])

    def test_same_direction_wins_over_area_line(self):
        p = self.profile(saved=[self.cs_a])
        self.assertEqual(
            reasons_for(self.item(p, "Информатика Б"), p), ["Похоже на сохранённое: 09.03.01 в А университет"],
        )
        self.assertEqual(
            reasons_for(self.item(p, "Прикладная информатика Б"), p), ["В вашем списке 1 программа этой области"],
        )

    def test_type_signal_without_chip(self):
        p = self.profile(type_scores=self.SIGNAL, exams=EXAMS)
        self.assertEqual(p.strong_types, ["realistic"])
        self.assertAlmostEqual(p.type_signal["conventional"], 0.6)
        item = self.item(p, "Математика Б")  # математика — область Организатора, чипа нет
        # Вес 0.5 × 0.6 = 0.3 — interest_match нет, но программу подняли, причина видна
        self.assertFalse(item["interest_match"])
        self.assertEqual(reasons_for(item, p), ["Подходит по тесту: организатор"])

    def test_uninformative_quiz_gives_nothing(self):
        # 4+ сильных типа: ни веса от теста, ни причины «Подходит по тесту»
        p = self.profile(type_scores=self.FLAT, exams=EXAMS)
        self.assertEqual(p.strong_types, [])
        self.assertTrue(all(a.weight == 0 for a in p.areas.values()))
        for item in self.items(p):
            self.assertFalse(any(r.startswith("Подходит по тесту") for r in reasons_for(item, p)))

    def test_marked_by_quiz_keeps_old_wording(self):
        p = self.profile(interests={"design": ("on", "quiz")}, type_scores=self.FLAT)
        self.assertEqual(reasons_for(self.item(p, "Дизайн Б"), p), ["По тесту: творец"])

    def test_every_interest_match_has_reason(self):
        profiles = {
            "пусто": self.profile(),
            "только баллы": self.profile(exams=EXAMS),
            "вручную": self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS),
            "тест": self.profile(interests={"design": ("on", "quiz")}, type_scores=self.FLAT),
            "плоский тест": self.profile(type_scores=self.FLAT, exams=EXAMS),
            "сигнал без отметки": self.profile(type_scores=self.SIGNAL, exams=EXAMS),
            "сигнал + лайки + город": self.profile(type_scores=self.SIGNAL, liked=[self.a, self.b], city="Москва"),
            "плоский тест + лайки + город": self.profile(
                type_scores=self.FLAT, liked=[self.a, self.b], city="Москва"),
            "список": self.profile(saved=[self.cs_a, self.se_a]),
            "лайки": self.profile(liked=[self.a, self.b], exams=EXAMS),
            "исключение": self.profile(interests={"it": ("off", "manual")}, saved=[self.cs_a, self.se_a]),
            "всё сразу": self.profile(
                interests={"physics": ("on", "manual"), "design": ("off", "manual")},
                type_scores=self.FLAT, exams=EXAMS, saved=[self.cs_a], liked=[self.b], city="Москва"),
        }
        for name, p in profiles.items():
            for item in self.items(p):
                if item["interest_match"]:
                    with self.subTest(profile=name, program=item["program"].name):
                        self.assertTrue(reasons_for(item, p))


class AllAreasModeTests(ScoringTestCase):
    """Режим «все области»: области равны, остаются только бонусы программы (план, 3.3, 4.3)."""

    QUIZ = {"artistic": 90, "social": 55, "realistic": 55, "investigative": 55, "enterprising": 55, "conventional": 50}

    def setUp(self):
        self.saved = self.program(self.a, self.cs, "Информатика А", SAFE)
        self.program(self.b, self.cs, "Информатика Б", SAFE)     # то же направление, другой вуз
        self.program(self.b, self.design, "Дизайн Б", SAFE)       # область теста
        self.program(self.a, self.phys, "Физика А", SAFE)         # лайкнутый вуз
        self.program(self.b, self.econ, "Экономика Б", SAFE)      # город
        self.mode = self.profile(type_scores=self.QUIZ, exams=EXAMS, saved=[self.saved], liked=[self.a],
                                 city="Москва", all_areas=True)

    def test_areas_weightless_and_no_lead_types(self):
        p = self.mode
        self.assertTrue(p.all_areas_mode)
        self.assertTrue(all(a.weight == 0 and not a.reasons for a in p.areas.values()))
        self.assertEqual(p.lead_types, [])

    def test_only_program_level_reasons(self):
        reasons = {i["program"].name: reasons_for(i, self.mode) for i in self.items(self.mode)}
        self.assertEqual(reasons["Информатика Б"], ["Похоже на сохранённое: 09.03.01 в А университет"])
        self.assertEqual(reasons["Физика А"], ["Вуз в избранном"])
        self.assertEqual(reasons["Дизайн Б"], [])  # ни «По тесту», ни «Подходит по тесту»
        for item_reasons in reasons.values():
            self.assertFalse(any(r.startswith(("По тесту", "Подходит по тесту", "В вашем списке", "Отмечено"))
                                 for r in item_reasons))

    def test_program_bonuses_still_work(self):
        match = {i["program"].name: round(i["match"], 2) for i in self.items(self.mode)}
        self.assertEqual(match["Информатика Б"], round(weights.BONUS_SAME_DIRECTION + weights.BONUS_CITY, 2))
        self.assertEqual(match["Физика А"], weights.BONUS_LIKED_UNIVERSITY)
        self.assertEqual(match["Экономика Б"], weights.BONUS_CITY)
        self.assertEqual(match["Дизайн Б"], weights.BONUS_CITY)  # тест области не поднимает

    def test_perspective_by_program_reasons(self):
        result = perspective(self.items(self.mode), self.mode)
        self.assertIn(result["mode"], ("look", "confirm"))
        self.assertTrue(result["reasons"])
        empty = self.profile(type_scores=self.QUIZ, exams=EXAMS, all_areas=True)  # ни списка, ни лайков
        self.assertEqual(perspective(self.items(empty), empty)["mode"], "empty")
