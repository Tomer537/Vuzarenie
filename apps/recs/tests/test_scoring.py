"""Профиль и счёт программ и вузов. Номера сценариев — из плана, 12.1."""
from datetime import date

from django.contrib.sessions.backends.db import SessionStore as DjangoSession
from django.test import TestCase

from apps.catalog.models import Direction, Program, University
from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.quiz.models import InterestType, QuizResult
from apps.quiz.testing import quiz_result_data
from apps.recs import weights
from apps.recs.profile import UserContext, build_profile
from apps.recs.scoring import (
    chance_factor, diversify, evaluate_programs, featured, passing_per_exam, perspective, rank_universities, reasons_for,
    university_stats,
)
from apps.recs.store import SessionStore
from apps.scores.models import PassingScore, ProgramSubject, Subject


def quiz_result(top_types=(), top_areas=(), confidence="clear"):
    """Результат теста (версия 2) без базы — как его видит профиль."""
    return QuizResult(**quiz_result_data(list(top_types), list(top_areas), confidence))

# Русский 80 + математика 80 = 160. Проходной 140 → +20 надёжно, 155 → +5 реально,
# 170 → −10 мечта, 190 → −30 не хватает много.
EXAMS = {"scores": {"russian": 80, "math": 80}, "bonus": 0, "is_estimate": True}
SAFE, REAL, DREAM, LOW = 140, 155, 170, 190


class ScoringTestCase(TestCase):
    fixtures = ["quiz", "subjects"]

    @classmethod
    def setUpTestData(cls):
        # Год проходных в подвале кэшируется на час; прогреваем кэш, чтобы счёт запросов страниц не зависел
        # от того, какой тест первым отрисовал подвал
        from apps.scores.services import latest_year
        latest_year()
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

    def profile(self, interests=None, quiz=None, exams=None, saved=(), liked=(), city="", all_areas=False):
        store = SessionStore(DjangoSession())
        for code, (state, source) in (interests or {}).items():
            store.set(code, state, source)
        if city:
            store.set_prefs(city=city)
        if all_areas:
            store.set_all_areas(True)
        context = UserContext(
            quiz_result=quiz,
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
        quiz = quiz_result(["artistic"], ["design", "media", "philology"])
        p = self.profile(
            interests={"design": ("on", "quiz"), "physics": ("on", "manual"), "media": ("off", "manual")},
            quiz=quiz,
        )
        self.assertAlmostEqual(p.areas["design"].weight, weights.CONTRIB_QUIZ_ON)  # только отметка теста
        self.assertEqual(p.areas["physics"].weight, 1.0)
        self.assertEqual(p.areas["media"].weight, 0.0)
        self.assertEqual(p.areas["philology"].weight, 0.0)  # тип сильный, но чипа нет — веса нет
        self.assertEqual(p.areas["philology"].reasons, [])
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
        # Без данных — выше мечты с −10: запас оценивается по уровню вуза (≈ +7, × 0.4 за неуверенность),
        # а мечта с −10 — около 1%
        self.assertEqual(self.names(items), [
            "Экономика надёжно", "Физика реально", "Информатика без данных", "Дизайн мечта",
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


class StrengthOrderTests(ScoringTestCase):
    """«Самая сильная программа, куда вы проходите»: досягаемость × сила (план, 4.4–4.6)."""

    def test_safe_smallest_margin_first(self):
        # Сумма 160: проходной 150 → +10, 140 → +20, 120 → +40 — все «надёжно», интерес одинаковый.
        # Запаса +10 хватает, дальше решает сила: выше проходной — выше в списке
        for name, passing in [("+40", 120), ("+10", 150), ("+20", 140)]:
            self.program(self.a, self.phys, name, passing)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["+10", "+20", "+40"])

    def test_real_and_dream_closest_to_safe_first(self):
        for name, passing in [("реально 0", 160), ("реально +5", 155), ("мечта −15", 175), ("мечта −10", 170)]:
            self.program(self.a, self.phys, name, passing)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["реально +5", "реально 0", "мечта −10", "мечта −15"])

    def test_strong_with_margin_5_above_weak_with_40(self):
        # Запаса +5 уже хватает: программа на 35 баллов сильнее выше той, где запас +40
        self.program(self.a, self.phys, "реально +5", 155)
        self.program(self.a, self.phys, "надёжно +40", 120)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["реально +5", "надёжно +40"])

    def test_zero_margin_below_safe(self):
        # Запас 0 — уже риск: даже на 40 баллов сильнее, она ниже надёжной
        self.program(self.a, self.phys, "реально 0", 160)
        self.program(self.a, self.phys, "надёжно +40", 120)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["надёжно +40", "реально 0"])

    def test_stronger_university_first(self):
        # Одинаковый интерес и запас: выше программа сильного вуза (уровень — 70% вуз)
        for n in range(3):
            self.program(self.b, self.econ, f"Сильная {n}", 190)  # у вуза Б уровень 95
        self.program(self.a, self.phys, "Физика А +10", 150)
        self.program(self.b, self.phys, "Физика Б +10", 150)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p))[:2], ["Физика Б +10", "Физика А +10"])

    def test_paid_only_below_budget(self):
        # «Бюджет и платное»: где пройти можно только на платное — ниже бюджетной с тем же запасом
        paid = self.program(self.b, self.phys, "Физика платно")
        for code in ("russian", "math"):
            ProgramSubject.objects.create(program=paid, subject=self.subjects[code])
        PassingScore.objects.create(program=paid, year=2025, place_type="paid", score=150,
                                    source_url="https://example.com", checked_at=date(2026, 9, 30))
        self.program(self.a, self.phys, "Физика бюджет", 150)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["Физика бюджет", "Физика платно"])

    def test_unfit_last_even_at_strong_university(self):
        strong = self.program(self.b, self.phys, "Нужна физика", 199)
        ProgramSubject.objects.create(program=strong, subject=self.subjects["physics"])
        self.program(self.a, self.phys, "Мечта −20", 180)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p))[-1], "Нужна физика")

    def test_interest_still_above_strength(self):
        self.program(self.a, self.econ, "Экономика +10", 150)
        self.program(self.a, self.phys, "Физика +40", 120)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(self.items(p)), ["Физика +40", "Экономика +10"])

    def test_no_exams_by_passing_per_exam(self):
        # 180 за два экзамена (90 на экзамен) сильнее, чем 240 за три (80): сумма не сравнима, на экзамен — да
        self.program(self.a, self.phys, "Два экзамена", 180)
        three = self.program(self.a, self.phys, "Три экзамена", 240)
        ProgramSubject.objects.create(program=three, subject=self.subjects["physics"])
        self.program(self.a, self.phys, "Без проходных")
        self.assertEqual(self.names(self.items(self.profile())), ["Два экзамена", "Три экзамена", "Без проходных"])

    def test_choice_group_counts_once(self):
        program = self.program(self.a, self.phys, "Физика или информатика", 240)
        for code in ("physics", "informatics"):
            ProgramSubject.objects.create(program=program, subject=self.subjects[code], choice_group=1)
        self.assertEqual(passing_per_exam(self.items(self.profile())[0]), 80)

    def test_diversify_mixes_close_but_keeps_much_weaker_below(self):
        # Б сильнее А на 30 баллов: разнообразие не ставит программу А выше сильных программ Б,
        # сколько бы их ни было (штраф за повтор не ниже × 0.6)
        for n in range(30):
            self.program(self.b, self.phys, f"Б {n:02}", 150)
        self.program(self.a, self.phys, "А слабая", 120)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        self.assertEqual(self.names(diversify(self.items(p)))[-1], "А слабая")

    def test_diversify_alternates_equal_universities(self):
        for n in range(3):
            self.program(self.a, self.phys, f"А {n}", 150)
            self.program(self.b, self.phys, f"Б {n}", 150)
        p = self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS)
        universities = [i["university"].id for i in diversify(self.items(p))]
        self.assertTrue(all(x != y for x, y in zip(universities, universities[1:])))

    def test_universities_without_signals_by_level(self):
        for n in range(3):
            self.program(self.a, self.phys, f"Слабая {n}", 120)  # 60 на экзамен, зато программ больше
        self.program(self.b, self.phys, "Сильная", 190)       # 95 на экзамен
        empty = University.objects.create(name="В без проходных", slug="c", city="Москва")
        self.program(empty, self.phys, "Без данных")
        p = self.profile()
        ranked = rank_universities([self.a, empty, self.b], self.items(p), p)
        self.assertEqual(ranked, [self.b, self.a, empty])
        self.assertEqual((self.b.recs_level, empty.recs_level), (95, None))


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
        unsure = quiz_result(confidence="unclear")
        p = self.profile(quiz=unsure, exams=EXAMS)
        self.assertEqual(perspective(self.items(p), p)["mode"], "empty")

    def test_only_programs_with_reason(self):
        # Экономика весит 0.05 из-за лайка вуза В. Надёжная экономика Б лучше по счёту, но причины
        # у неё нет — советуем экономику лайкнутого В («Вуз в избранном»)
        liked = University.objects.create(name="В любимый", slug="liked", city="Казань")
        self.program(self.b, self.econ, "Экономика Б", SAFE)
        self.program(liked, self.econ, "Экономика В", DREAM)
        p = self.profile(interests={"law": ("on", "manual")}, liked=[liked], exams=EXAMS)
        result = perspective(self.items(p), p)
        self.assertEqual(result["item"]["program"].name, "Экономика В")
        self.assertIn("Вуз в избранном", result["reasons"])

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

    # Повторный тест Глеба: четыре типа в пределах 15 — тест ничего не различает, чипов не отмечает
    FLAT = quiz_result(confidence="unclear")  # тест ничего не различает
    # Практик сильный, подходящие области — его; математика (организатор) в них не вошла
    SIGNAL = quiz_result(["realistic"], ["engineering", "architecture", "it"])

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

    def test_quiz_without_chips_gives_nothing(self):
        # Тест пройден, но чипы не отмечены: у неотмеченных областей вес от теста 0 и причин про тест нет
        for scores in (self.SIGNAL, self.FLAT):
            p = self.profile(quiz=scores, exams=EXAMS)
            with self.subTest(scores=scores):
                self.assertTrue(all(a.weight == 0 for a in p.areas.values()))
                for item in self.items(p):
                    self.assertFalse(any("тест" in r for r in reasons_for(item, p)))
                    self.assertEqual(item["match"], 0)

    def test_uninformative_quiz_has_no_strong_types(self):
        self.assertEqual(self.profile(quiz=self.FLAT).strong_types, [])
        self.assertEqual(self.profile(quiz=self.SIGNAL).strong_types, ["realistic"])

    def test_marked_by_quiz_keeps_old_wording(self):
        p = self.profile(interests={"design": ("on", "quiz")}, quiz=self.FLAT)
        self.assertEqual(reasons_for(self.item(p, "Дизайн Б"), p), ["По тесту: творец"])

    def test_every_interest_match_has_reason(self):
        profiles = {
            "пусто": self.profile(),
            "только баллы": self.profile(exams=EXAMS),
            "вручную": self.profile(interests={"physics": ("on", "manual")}, exams=EXAMS),
            "тест": self.profile(interests={"design": ("on", "quiz")}, quiz=self.FLAT),
            "плоский тест": self.profile(quiz=self.FLAT, exams=EXAMS),
            "сигнал без отметки": self.profile(quiz=self.SIGNAL, exams=EXAMS),
            "сигнал + лайки + город": self.profile(quiz=self.SIGNAL, liked=[self.a, self.b], city="Москва"),
            "плоский тест + лайки + город": self.profile(
                quiz=self.FLAT, liked=[self.a, self.b], city="Москва"),
            "список": self.profile(saved=[self.cs_a, self.se_a]),
            "лайки": self.profile(liked=[self.a, self.b], exams=EXAMS),
            "исключение": self.profile(interests={"it": ("off", "manual")}, saved=[self.cs_a, self.se_a]),
            "всё сразу": self.profile(
                interests={"physics": ("on", "manual"), "design": ("off", "manual")},
                quiz=self.FLAT, exams=EXAMS, saved=[self.cs_a], liked=[self.b], city="Москва"),
        }
        for name, p in profiles.items():
            for item in self.items(p):
                if item["interest_match"]:
                    with self.subTest(profile=name, program=item["program"].name):
                        self.assertTrue(reasons_for(item, p))


class AllAreasModeTests(ScoringTestCase):
    """Режим «все области»: области равны, остаются только бонусы программы (план, 3.3, 4.3)."""

    QUIZ = quiz_result(["artistic"], ["design", "media", "philology"])

    def setUp(self):
        self.saved = self.program(self.a, self.cs, "Информатика А", SAFE)
        self.program(self.b, self.cs, "Информатика Б", SAFE)     # то же направление, другой вуз
        self.program(self.b, self.design, "Дизайн Б", SAFE)       # область теста
        self.program(self.a, self.phys, "Физика А", SAFE)         # лайкнутый вуз
        self.program(self.b, self.econ, "Экономика Б", SAFE)      # город
        self.mode = self.profile(quiz=self.QUIZ, exams=EXAMS, saved=[self.saved], liked=[self.a],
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
        empty = self.profile(quiz=self.QUIZ, exams=EXAMS, all_areas=True)  # ни списка, ни лайков
        self.assertEqual(perspective(self.items(empty), empty)["mode"], "empty")
