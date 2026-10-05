"""Тесты движка адаптивного теста: без базы, на искусственном банке (план адаптивного теста, 12.1, № 1–10)."""
import math
import random
from collections import Counter
from itertools import count

from django.test import SimpleTestCase

from .. import config
from ..engine import (
    CHECK, CLEAR, MIXED, UNCLEAR, Bank, Item, Tally, _Run, assess, progress, replay, strong_of,
)

# Типы и области как на сайте: у исследователя 4 области, у практика и творца по 3, у остальных по 2
TYPE_AREAS = {
    "realistic": ["engineering", "architecture", "it"],
    "investigative": ["physics", "chemistry", "biology", "medicine"],
    "artistic": ["design", "media", "philology"],
    "social": ["psychology", "history"],
    "enterprising": ["management", "law"],
    "conventional": ["economics", "math"],
}


def make_bank(general=8, per_area=6, area_items=None):
    """Банк из пронумерованных занятий. area_items — {область: сколько занятий} вместо per_area."""
    ids = count(1)
    items = {}
    for t, areas in TYPE_AREAS.items():
        for _ in range(general):
            i = next(ids)
            items[i] = Item(i, t)
        for area in areas:
            for _ in range((area_items or {}).get(area, per_area)):
                i = next(ids)
                items[i] = Item(i, t, area)
    return Bank(items, {t: list(a) for t, a in TYPE_AREAS.items()})


BANK = make_bank()


def liking(type_code=None, area=None):
    """Насколько нравятся области: всё 0.2, области типа 0.9, одна область 1.0."""
    u = {a: 0.2 for areas in TYPE_AREAS.values() for a in areas}
    if type_code:
        for a in TYPE_AREAS[type_code]:
            u[a] = 0.9
    if area:
        u[area] = 1.0
    return u


def utility(u, item):
    if item.area_code:
        return u[item.area_code]
    values = [u[a] for a in TYPE_AREAS[item.type_code]]
    return 0.5 * max(values) + 0.5 * sum(values) / len(values)


def persona(u, seed=0, ms=2500):
    """Ответчик как в симуляции (12.2): чем больше разница, тем вернее выбор."""
    rng = random.Random(seed)

    def choose(pair, bank, answers):
        d = utility(u, bank.items[pair.a]) - utility(u, bank.items[pair.b])
        if rng.random() < (0.15 if abs(d) < 0.2 else 0.03):
            return "none", ms
        return ("a" if rng.random() < 1 / (1 + math.exp(-d / 0.15)) else "b"), ms
    return choose


def always(choice, ms=2000):
    return lambda pair, bank, answers: (choice, ms)


def coin(seed, ms=2500):
    rng = random.Random(seed)
    return lambda pair, bank, answers: (rng.choice("ab"), ms)


def play(choose, seed=1, bank=BANK):
    """Проходит тест до конца. Возвращает (последний Snapshot, ответы, показанные пары по шагам)."""
    answers, shown = [], []
    while True:
        snap = replay(bank, seed, answers)
        if snap.pending is None:
            return snap, answers, shown
        pair = snap.pending
        shown.append((snap.stage, pair))
        choice, ms = choose(pair, bank, answers)
        answers.append({"a": pair.a, "b": pair.b, "choice": choice, "kind": pair.kind, "ms": ms})


class ScoreTests(SimpleTestCase):
    """Счёт Брэдли — Терри (5.2)."""

    def test_no_answers_is_half_and_never_100(self):
        t = Tally("xyz")
        self.assertEqual(t.scores(), {"x": 0.5, "y": 0.5, "z": 0.5})
        for _ in range(20):
            t.add("x", "y", "a")
        self.assertLess(t.score("x"), 1)

    def test_equal_opponents_give_plain_share(self):
        """Два равных соперника, по разу выиграли друг у друга — у обоих 0.5, как (1 + 1) / (2 + 2)."""
        t = Tally("xy")
        t.add("x", "y", "a")
        t.add("x", "y", "b")
        self.assertAlmostEqual(t.score("x"), 0.5)

    def test_losing_to_strong_costs_less_than_losing_to_weak(self):
        t = Tally(["top", "second", "third", "weak1", "weak2"])
        for weak in ("weak1", "weak2"):
            t.add("top", weak, "a")
            t.add("second", weak, "a")
            t.add("third", weak, "a")
        t.add("top", "second", "a")    # second проиграл сильному
        t.add("third", "weak1", "b")   # third проиграл слабому
        self.assertGreater(t.score("second"), t.score("third"))


class StrongTypesTests(SimpleTestCase):
    """Сильные типы (5.3): не ниже «лучший − TYPE_GAP» и не ниже STRONG_MIN. Раньше это считал apps/recs."""

    ORDER = list(TYPE_AREAS)

    def test_gap_keeps_close_second_type(self):
        scores = dict.fromkeys(self.ORDER, 0.4)
        scores.update(realistic=0.80, artistic=0.80 - config.TYPE_GAP)
        self.assertEqual(strong_of(scores, self.ORDER), ["realistic", "artistic"])
        scores["artistic"] -= 0.01
        self.assertEqual(strong_of(scores, self.ORDER), ["realistic"])

    def test_strong_min(self):
        scores = dict.fromkeys(self.ORDER, 0.4)
        scores["realistic"] = config.STRONG_MIN - 0.01
        self.assertEqual(strong_of(scores, self.ORDER), [])

    def test_more_than_max_strong_is_flat(self):
        scores = dict.fromkeys(self.ORDER, 0.6)
        self.assertEqual(len(strong_of(scores, self.ORDER)), 6)
        self.assertEqual(assess(6, 0.9, 0, 0, 2000), (UNCLEAR, "flat"))


class Stage1Tests(SimpleTestCase):
    def test_1_nine_pairs_each_type_three_times_no_repeats(self):
        for seed in range(20):
            _, _, shown = play(coin(seed), seed=seed)
            first = [pair for stage, pair in shown[:9]]
            self.assertTrue(all(stage == 1 for stage, _ in shown[:9]))
            self.assertNotEqual(shown[9][0], 1)  # десятый вопрос — уже этап 2
            types = [(BANK.items[p.a].type_code, BANK.items[p.b].type_code) for p in first]
            self.assertTrue(all(x != y for x, y in types))
            self.assertEqual(Counter(t for pair in types for t in pair), Counter({t: 3 for t in TYPE_AREAS}))
            self.assertEqual(len({frozenset(pair) for pair in types}), 9)
            self.assertTrue(all(BANK.items[i].area_code is None for p in first for i in (p.a, p.b)))


class DeterminismTests(SimpleTestCase):
    def test_2_same_seed_and_answers_give_same_pair(self):
        _, answers, _ = play(persona(liking("artistic")), seed=7)
        for n in (0, 5, 12, len(answers) - 1):
            self.assertEqual(replay(BANK, 7, answers[:n]).pending, replay(BANK, 7, answers[:n]).pending)

    def test_2_other_seed_gives_other_items(self):
        first = [replay(BANK, seed, []).pending for seed in range(10)]
        self.assertGreater(len({(p.a, p.b) for p in first}), 5)
        _, a1, _ = play(always("a"), seed=1)
        _, a2, _ = play(always("a"), seed=2)
        self.assertNotEqual([(x["a"], x["b"]) for x in a1], [(x["a"], x["b"]) for x in a2])

    def test_prompts_alternate_by_step(self):
        _, _, shown = play(coin(3), seed=3)
        self.assertEqual([p.prompt for _, p in shown[:len(config.PROMPTS)]], config.PROMPTS)  # этап 1 — 9 вопросов


class ItemsTests(SimpleTestCase):
    def test_3_items_do_not_repeat_except_checks(self):
        for seed in range(30):
            _, answers, _ = play(persona(liking("social"), seed), seed=seed)
            regular = [i for x in answers if x["kind"] != CHECK for i in (x["a"], x["b"])]
            self.assertEqual(len(regular), len(set(regular)), seed)

    def test_check_pair_is_the_most_decisive(self):
        """Проверочная пара — с наибольшей разницей счетов сторон в момент показа (5.7)."""
        _, answers, shown = play(persona(liking("realistic")), seed=4)
        i = next(i for i, x in enumerate(answers) if x["kind"] == CHECK)
        snap = replay(BANK, 4, answers[:i])
        gap = lambda x: abs(snap.type_scores[BANK.items[x["a"]].type_code] - snap.type_scores[BANK.items[x["b"]].type_code])
        stage1 = [x for x in answers[:9] if x["choice"] != "none"]
        repeated = next(x for x in stage1 if (x["b"], x["a"]) == (answers[i]["a"], answers[i]["b"]))
        self.assertAlmostEqual(gap(repeated), max(gap(x) for x in stage1))

    def test_check_pair_repeats_earlier_pair_with_sides_swapped(self):
        _, answers, shown = play(persona(liking("realistic")), seed=4)
        checks = [i for i, x in enumerate(answers) if x["kind"] == CHECK]
        self.assertEqual(len(checks), config.CHECKS)
        for i in checks:
            earlier = [(x["a"], x["b"]) for x in answers[:i] if x["kind"] != CHECK and x["choice"] != "none"]
            self.assertIn((answers[i]["b"], answers[i]["a"]), earlier)
        # первая — сразу после 2-го ответа этапа 2, и это повтор пары этапа 1
        stage2 = [i for i, (stage, p) in enumerate(shown) if stage == 2 and p.kind != CHECK]
        self.assertEqual(checks[0], stage2[1] + 1)
        self.assertIn((answers[checks[0]]["b"], answers[checks[0]]["a"]),
                      [(x["a"], x["b"]) for x in answers[:9]])


class SidesTests(SimpleTestCase):
    def test_4_always_left_is_rarely_clear(self):
        clear = sum(play(always("a"), seed=seed)[0].result.confidence == CLEAR for seed in range(200))
        self.assertLessEqual(clear, 20)


class PersonaTests(SimpleTestCase):
    def test_5_one_type_comes_first(self):
        for t in TYPE_AREAS:
            snap, _, _ = play(persona(liking(t), seed=11), seed=11)
            self.assertEqual(snap.result.top_types[:1], [t], snap.result)


class LengthTests(SimpleTestCase):
    def test_6_length_between_20_and_31(self):
        choosers = [
            lambda s: persona(liking("investigative"), s),
            lambda s: persona(liking("social", "history"), s),
            lambda s: persona({a: 0.6 for areas in TYPE_AREAS.values() for a in areas}, s),
            lambda s: coin(s),
            lambda s: always("a"),
            lambda s: always("none"),
        ]
        lengths = []
        for make in choosers:
            for seed in range(40):
                snap, answers, _ = play(make(seed), seed=seed)
                lengths.append(len(answers))
                self.assertEqual(snap.result.questions_count, len(answers))
        self.assertGreaterEqual(min(lengths), config.MIN_LENGTH)
        self.assertLessEqual(max(lengths), config.MAX_LENGTH)

    def test_progress_and_remaining(self):
        snap = replay(BANK, 1, [])
        self.assertEqual(snap.remaining, 9 + config.EST2 + config.EST3 + config.CHECKS)
        self.assertEqual(progress(0, snap.remaining), 0)
        final, answers, _ = play(coin(1), seed=1)
        self.assertEqual(final.remaining, 0)
        self.assertEqual(final.stage, 4)


def reverse_checks(n, base):
    """Как base, но в первых n проверочных парах выбирает противоположное прошлому выбору."""
    flipped = [0]

    def choose(pair, bank, answers):
        if pair.kind == CHECK and flipped[0] < n:
            flipped[0] += 1
            original = next(x for x in reversed(answers) if {x["a"], x["b"]} == {pair.a, pair.b})
            chosen = original["a"] if original["choice"] == "a" else original["b"]
            return ("b" if pair.a == chosen else "a"), 2500
        return base(pair, bank, answers)
    return choose


class ConfidenceTests(SimpleTestCase):
    def test_7_one_contradiction_is_not_clear(self):
        for seed in range(10):
            snap, _, _ = play(reverse_checks(1, persona(liking("artistic"), seed)), seed=seed)
            self.assertGreaterEqual(snap.result.contradictions, 1)
            self.assertIn(snap.result.confidence, (MIXED, UNCLEAR))

    def test_7_two_contradictions_are_unclear_inconsistent(self):
        for seed in range(10):
            snap, _, _ = play(reverse_checks(2, persona(liking("artistic"), seed)), seed=seed)
            self.assertEqual((snap.result.confidence, snap.result.reason), (UNCLEAR, "inconsistent"))
            self.assertEqual(snap.result.top_types, [])
            self.assertEqual(snap.result.top_areas, [])

    def test_8_undecided(self):
        """«Не могу выбрать» на всех вопросах этапа 3 и в проверочных — не меньше 40% ответов."""
        base = persona(liking("conventional"), 5)

        def choose(pair, bank, answers):
            snap = replay(bank, 5, answers)
            if snap.stage == 3 or pair.kind == CHECK:
                return "none", 2500
            return base(pair, bank, answers)

        snap, _, _ = play(choose, seed=5)
        self.assertGreaterEqual(snap.result.none_share, config.NONE_SHARE_MAX)
        self.assertEqual((snap.result.confidence, snap.result.reason), (UNCLEAR, "undecided"))

    def test_9_too_fast(self):
        snap, _, _ = play(persona(liking("enterprising"), 2, ms=500), seed=2)
        self.assertEqual(snap.result.median_ms, 500)
        self.assertEqual((snap.result.confidence, snap.result.reason), (UNCLEAR, "too_fast"))

    def test_assess_order(self):
        cases = [
            ((0, 0.9, 0, 0, 2000), (UNCLEAR, "flat")),
            ((4, 0.9, 0, 0, 2000), (UNCLEAR, "flat")),
            ((1, 0.6, 0, 0, 2000), (UNCLEAR, "inconsistent")),
            ((1, 0.9, 2, 0, 2000), (UNCLEAR, "inconsistent")),
            ((1, 0.9, 0, 0.4, 2000), (UNCLEAR, "undecided")),
            ((1, 0.9, 0, 0, 600), (UNCLEAR, "too_fast")),
            ((3, 0.9, 0, 0, 2000), (MIXED, "")),
            ((1, config.CONSIST_CLEAR - 0.01, 0, 0, 2000), (MIXED, "")),
            ((2, 0.9, 1, 0, 2000), (MIXED, "")),
            ((2, 0.9, 0.5, 0, 2000), (CLEAR, "")),
            ((1, config.CONSIST_CLEAR, 0, config.NONE_SHARE_MAX - 0.01, config.FAST_MS), (CLEAR, "")),
        ]
        for args, expected in cases:
            self.assertEqual(assess(*args), expected, args)

    def test_clear_persona_has_top_areas_of_its_type(self):
        snap, _, _ = play(persona(liking("investigative", "chemistry"), 3), seed=3)
        result = snap.result
        self.assertIn(result.confidence, (CLEAR, MIXED))  # доля clear — цель симуляции (12.2)
        self.assertIn("chemistry", result.top_areas)
        self.assertTrue(2 <= len(result.top_areas) <= config.TOP_AREAS_MAX)
        self.assertTrue(all(s < 100 for s in result.type_scores.values()))  # 100% не бывает


class TopAreasTests(SimpleTestCase):
    """Подходящие области (6.1): лучшая область каждого сильного типа, потом добор с AREA_GAP."""

    def top(self, strong, area_scores, candidates=None):
        run = _Run(BANK, 1)
        run.candidates = candidates or list(area_scores)
        run.strong_raw = lambda: list(strong)
        run.areas.scores = lambda: {a: area_scores.get(a, 0.5) for a in BANK.areas}
        run.areas.seen = {a: int(a in area_scores) for a in BANK.areas}
        return run.top_areas()

    # Результат #59: сильные практик и исследователь, экономика пришла из контрольной пары
    SCORES_59 = {"engineering": 0.79, "economics": 0.65, "medicine": 0.61, "architecture": 0.56,
                 "chemistry": 0.45, "it": 0.44, "physics": 0.37, "biology": 0.32}

    def test_each_strong_type_gets_its_best_area_first(self):
        top = self.top(["realistic", "investigative"], self.SCORES_59)
        self.assertEqual(top, ["engineering", "medicine"])  # экономика — несильный тип, архитектура 56 < 79 − 15

    def test_foreign_area_never_in_top(self):
        scores = {**self.SCORES_59, "economics": 0.90}  # чужая область из контрольной пары лучше всех
        top = self.top(["realistic", "investigative"], scores)
        self.assertEqual(top, ["engineering", "medicine"])
        scores["architecture"] = 0.70  # своя область близко к лучшей — добирается
        self.assertEqual(self.top(["realistic", "investigative"], scores), ["engineering", "medicine", "architecture"])  # сначала лучшая каждого типа, потом добор

    def test_one_strong_type_second_area_of_same_type(self):
        top = self.top(["realistic"], {"engineering": 0.8, "economics": 0.75, "it": 0.4})
        self.assertEqual(top, ["engineering", "it"])  # вторая всегда, но только своего типа

    def test_strong_type_without_shown_areas_gets_nothing(self):
        top = self.top(["realistic", "social"], {"engineering": 0.8, "it": 0.7, "economics": 0.75})
        self.assertEqual(top, ["engineering", "it"])  # у социального нет показанных областей

    def test_no_strong_types_by_score(self):
        top = self.top([], {"physics": 0.66, "it": 0.8, "law": 0.7, "media": 0.3})
        self.assertEqual(top, ["it", "law", "physics"])  # первые две всегда, физика 0.66 ≥ 0.65

    def test_never_more_than_max(self):
        scores = {a: 0.7 for a in ["engineering", "it", "physics", "chemistry", "design", "media"]}
        self.assertEqual(len(self.top(["realistic", "investigative", "artistic"], scores)), config.TOP_AREAS_MAX)


class BankChangesTests(SimpleTestCase):
    def test_10_area_without_items_never_shown(self):
        bank = make_bank(area_items={"law": 0, "management": 1})
        for seed in range(15):
            snap, answers, _ = play(persona(liking("enterprising"), seed), seed=seed, bank=bank)
            areas = Counter(bank.items[i].area_code for x in answers if x["kind"] != CHECK for i in (x["a"], x["b"]))
            self.assertNotIn("law", areas)
            self.assertLessEqual(areas["management"], 1)
            self.assertNotIn("law", snap.result.top_areas)

    def test_10_answer_on_deleted_item_is_skipped(self):
        _, answers, _ = play(persona(liking("artistic")), seed=9)
        removed = answers[3]["a"]
        items = {i: item for i, item in BANK.items.items() if i != removed}
        bank = Bank(items, BANK.type_areas)
        snap = replay(bank, 9, answers)  # не падает
        skipped = sum(1 for x in answers if removed in (x["a"], x["b"]))
        if snap.pending is None:
            self.assertEqual(snap.result.questions_count, len(answers) - skipped)
        self.assertEqual(snap.step, len(answers))

    def test_extra_answers_after_finish_are_ignored(self):
        snap, answers, _ = play(coin(4), seed=4)
        again = replay(BANK, 4, answers + answers[:3])
        self.assertIsNone(again.pending)
        self.assertEqual(again.result, snap.result)
