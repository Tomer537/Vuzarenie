"""Адаптивный тест: чистая логика без Django, базы, request и сессии (план адаптивного теста, 5–6).

Единственная точка входа — replay(bank, seed, answers). Она каждый раз проигрывает все ответы
с самого начала и возвращает Snapshot: текущий этап, следующую пару (или None) и результат.
Этап и счета нигде не хранятся: следующая пара однозначно вычисляется из seed, ответов и банка.

Случайность — только random.Random(f"{seed}:{шаг}"), где шаг — сколько ответов уже дано.
Поэтому перезагрузка страницы показывает ту же пару, а другой seed — другие занятия.

Ответ — словарь {"a": id, "b": id, "choice": "a" | "b" | "none", "kind": "pair" | "control" | "check",
"ms": время ответа}. a — занятие слева, b — справа.
"""
from __future__ import annotations

import math
import random
import statistics
from collections import Counter
from dataclasses import dataclass, field

from . import config

PAIR, CONTROL, CHECK = "pair", "control", "check"
A, B, NONE = "a", "b", "none"
CLEAR, MIXED, UNCLEAR = "clear", "mixed", "unclear"
FINISHED = 4  # Snapshot.stage, когда тест закончен
EPS = 1e-9    # счета — дроби, сравниваем с запасом на погрешность float


# ---------- Данные ----------

@dataclass(frozen=True)
class Item:
    id: int
    type_code: str
    area_code: str | None = None  # None — общее занятие типа


@dataclass
class Bank:
    """Активные занятия и типы с их областями. Порядок type_areas — порядок типов на сайте."""

    items: dict[int, Item]
    type_areas: dict[str, list[str]]  # тип → коды его областей (по main_type)

    def __post_init__(self):
        self.types = list(self.type_areas)
        self.areas = [a for areas in self.type_areas.values() for a in areas]
        self.area_type = {a: t for t, areas in self.type_areas.items() for a in areas}
        self.general = {t: [] for t in self.types}  # тип → id общих занятий
        self.by_area = {a: [] for a in self.areas}  # область → id её занятий
        for item in sorted(self.items.values(), key=lambda i: i.id):
            if item.area_code is None:
                self.general.setdefault(item.type_code, []).append(item.id)
            else:
                self.by_area.setdefault(item.area_code, []).append(item.id)


@dataclass
class Pair:
    a: int        # id занятия слева
    b: int        # id занятия справа
    kind: str     # "pair" | "control" | "check"
    prompt: str


@dataclass
class Result:
    type_scores: dict[str, int]   # проценты всех типов
    top_types: list[str]          # сильные типы, лучший первым; при unclear пусто
    area_scores: dict[str, int]   # проценты областей, которые были в парах
    top_areas: list[str]          # подходящие области, лучшая первой; при unclear пусто
    consistency: float            # 0–1
    confidence: str               # clear / mixed / unclear
    reason: str                   # flat / inconsistent / undecided / too_fast или ""
    questions_count: int
    contradictions: float         # в проверочных парах
    none_share: float             # доля «Не могу выбрать»
    median_ms: int | None


@dataclass
class Snapshot:
    stage: int                     # 1, 2, 3; 4 — тест закончен
    pending: Pair | None           # None — тест закончен
    step: int                      # сколько ответов учтено (len(answers))
    type_scores: dict[str, float]  # доли 0–1
    area_scores: dict[str, float]
    strong_types: list[str]        # сильные типы сейчас (больше MAX_STRONG — пусто)
    candidates: list[str]          # области-кандидаты этапа 3
    remaining: int                 # примерно сколько вопросов осталось
    result: Result | None          # заполнен, когда pending is None


@dataclass
class Step:
    """Учтённый ответ: занятия, выбор, вид пары и этап, на котором ответили."""

    a: Item
    b: Item
    choice: str
    kind: str
    stage: int
    ms: int | None

    def chosen(self):
        return {A: self.a, B: self.b}.get(self.choice)

    def rejected(self):
        return {A: self.b, B: self.a}.get(self.choice)


# ---------- Счёт Брэдли — Терри (5.2) ----------

class Tally:
    """Счёт с учётом силы соперника.

    У каждого типа (области) есть сила s. Вероятность, что x выберут против y, — s_x / (s_x + s_y).
    Силы подбираются так, чтобы эти вероятности лучше всего объясняли ответы. Сглаживание —
    воображаемый «средний» соперник силы 1, у которого каждый выиграл один раз и один раз проиграл.
    score = s / (s + 1) — шанс, что выберут против среднего. Если все соперники средние,
    это ровно (wins + 1) / (seen + 2).
    """

    def __init__(self, keys):
        self.wins = dict.fromkeys(keys, 0.0)
        self.seen = dict.fromkeys(keys, 0)
        self.games = Counter()  # {frozenset((x, y)): сколько раз были в паре}
        self.strength = dict.fromkeys(keys, 1.0)
        self.solved = True

    def add(self, x, y, choice):
        """x — слева (a), y — справа (b)."""
        self.seen[x] += 1
        self.seen[y] += 1
        self.games[frozenset((x, y))] += 1
        if choice == A:
            self.wins[x] += 1
        elif choice == B:
            self.wins[y] += 1
        else:
            self.wins[x] += config.NONE_VALUE
            self.wins[y] += config.NONE_VALUE
        self.solved = False

    def solve(self):
        """Силы с наибольшим правдоподобием: метод Ньютона по log s до сходимости (BT_TOLERANCE).

        Старт — прошлые силы. Кто ни разу не был в паре, остаётся с силой 1 (score 0.5).
        """
        if self.solved:
            return
        keys = [k for k in self.wins if self.seen[k]]
        index = {k: i for i, k in enumerate(keys)}
        games = [(index[x], index[y], n) for x, y, n in ((*sorted(p), n) for p, n in self.games.items())]
        wins = [self.wins[k] + 1 for k in keys]  # +1 — победа над средним соперником
        theta = [math.log(self.strength[k]) for k in keys]
        size = len(keys)
        for _ in range(config.BT_MAX_ITER):
            grad, hess = list(wins), [[0.0] * size for _ in range(size)]
            for i, t in enumerate(theta):  # средний соперник: 1 победа и 1 поражение
                p = 1 / (1 + math.exp(-t))
                grad[i] -= 2 * p
                hess[i][i] += 2 * p * (1 - p)
            for i, j, n in games:
                p = 1 / (1 + math.exp(theta[j] - theta[i]))
                grad[i] -= n * p
                grad[j] -= n * (1 - p)
                w = n * p * (1 - p)
                hess[i][i] += w
                hess[j][j] += w
                hess[i][j] -= w
                hess[j][i] -= w
            step = _solve_linear(hess, grad)
            longest = max((abs(d) for d in step), default=0.0)
            if longest > 2:  # большой шаг в начале — укорачиваем, чтобы не перескочить
                step = [d * 2 / longest for d in step]
            theta = [t + d for t, d in zip(theta, step)]
            if longest < config.BT_TOLERANCE:
                break
        for k, t in zip(keys, theta):
            self.strength[k] = math.exp(t)
        self.solved = True

    def score(self, key):
        self.solve()
        s = self.strength[key]
        return s / (s + 1)

    def scores(self):
        self.solve()
        return {key: s / (s + 1) for key, s in self.strength.items()}


def _solve_linear(matrix, vector):
    """Решает matrix · x = vector методом Гаусса. Матрица симметричная положительно определённая."""
    n = len(vector)
    a = [row[:] + [vector[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = a[col][col]
        for row in range(col + 1, n):
            factor = a[row][col] / pivot
            if factor:
                for k in range(col, n + 1):
                    a[row][k] -= factor * a[col][k]
    x = [0.0] * n
    for row in range(n - 1, -1, -1):
        x[row] = (a[row][n] - sum(a[row][k] * x[k] for k in range(row + 1, n))) / a[row][row]
    return x


def percent(score):
    return round(score * 100)


def strong_of(scores, order):
    """Сильные типы (5.3): не ниже «лучший − TYPE_GAP» и не ниже STRONG_MIN. Без отсечки MAX_STRONG."""
    if not scores:
        return []
    best = max(scores.values())
    strong = [
        t for t in order
        if scores[t] >= best - config.TYPE_GAP - EPS and scores[t] >= config.STRONG_MIN - EPS
    ]
    return sorted(strong, key=lambda t: (-scores[t], order.index(t)))


def assess(strong_count, consistency, contradictions, none_share, median_ms):
    """Уверенность и её причина (6.2). Условия проверяются сверху вниз."""
    if strong_count == 0 or strong_count > config.MAX_STRONG:
        return UNCLEAR, "flat"
    if consistency < config.CONSIST_UNCLEAR - EPS:
        return UNCLEAR, "inconsistent"
    if contradictions >= config.CONTRADICTIONS_UNCLEAR - EPS:
        return UNCLEAR, "inconsistent"
    if none_share >= config.NONE_SHARE_MAX - EPS:
        return UNCLEAR, "undecided"
    if median_ms is not None and median_ms < config.FAST_MS:
        return UNCLEAR, "too_fast"
    if (strong_count == config.MAX_STRONG or consistency < config.CONSIST_CLEAR - EPS
            or contradictions >= config.CONTRADICTIONS_MIXED - EPS):
        return MIXED, ""
    return CLEAR, ""


# ---------- Прохождение ----------

class _Run:
    """Состояние одного прохождения. Создаётся заново при каждом replay."""

    def __init__(self, bank: Bank, seed: int):
        self.bank, self.seed = bank, seed
        self.types = Tally(bank.types)
        self.areas = Tally(bank.areas)
        self.used: set[int] = set()
        self.history: list[Step] = []
        self.step = 0                    # сколько ответов пройдено, включая пропущенные
        self.stage = 1
        self.stage_over = False          # этап закончен, но могла остаться проверочная пара
        self.count = {1: 0, 2: 0, 3: 0}  # ответов этапа (без проверочных)
        self.checks: dict[int, str | None] = {1: None, 2: None}  # None / "done" / "skipped"
        self.contradictions = 0.0
        self.type_pair_seen = Counter()  # пары типов на этапах 1–2
        self.strong_history: list[frozenset] = []

        # Этап 1: типы делятся на две тройки, каждый тип первой встречается с каждым второй
        rng = random.Random(f"{seed}:0")
        order = list(bank.types)
        rng.shuffle(order)
        half = len(order) // 2
        self.plan = [(x, y) for x in order[:half] for y in order[half:]]
        rng.shuffle(self.plan)
        self.plan_done: set[frozenset] = set()

        # Этап 3
        self.basis: list[str] = []       # типы, чьи области стали кандидатами
        self.candidates: list[str] = []
        self.shows = Counter()           # показов области на этапе 3
        self.area_pair_seen = Counter()
        self.top_history: list[frozenset] = []

    # ----- общее -----

    def rng(self):
        return random.Random(f"{self.seed}:{self.step}")

    def prompt(self):
        return config.PROMPTS[self.step % len(config.PROMPTS)]

    def ranked_types(self):
        scores = self.types.scores()
        return sorted(self.bank.types, key=lambda t: (-scores[t], self.bank.types.index(t)))

    def strong_raw(self):
        return strong_of(self.types.scores(), self.bank.types)

    def type_pool(self, type_code):
        """Неиспользованные занятия типа; кончились общие — занятия его областей (4.2)."""
        pool = [i for i in self.bank.general.get(type_code, []) if i not in self.used]
        if not pool:
            for area in self.bank.type_areas.get(type_code, []):
                pool += [i for i in self.bank.by_area[area] if i not in self.used]
        return pool

    def area_pool(self, area):
        return [i for i in self.bank.by_area.get(area, []) if i not in self.used]

    def make_pair(self, pool_x, pool_y, kind, rng):
        x, y = rng.choice(pool_x), rng.choice(pool_y)
        if rng.random() < 0.5:  # сторона каждого занятия случайна
            x, y = y, x
        return Pair(a=x, b=y, kind=kind, prompt=self.prompt())

    def pick_neighbours(self, ranked, scores, seen, rng):
        """Соседи по счёту в топ-4, пара не чаще PAIR_REPEAT_MAX, наименьшая разница (5.5)."""
        def collect(index_pairs):
            out = []
            for i, j in index_pairs:
                if j < len(ranked):
                    pair = (ranked[i], ranked[j])
                    if seen[frozenset(pair)] < config.PAIR_REPEAT_MAX:
                        out.append(pair)
            return out

        n = config.TOP_NEIGHBOURS
        options = collect([(i, i + 1) for i in range(n - 1)])
        if not options:
            options = collect([(n - 1, n), (0, 2)])
        if not options:
            return None

        def key(pair):
            return (round(abs(scores[pair[0]] - scores[pair[1]]), 9), seen[frozenset(pair)])

        best = min(key(p) for p in options)
        return rng.choice([p for p in options if key(p) == best])

    # ----- выбор следующей пары -----

    def next_pair(self):
        """Следующая пара или None. Заодно переводит этапы — поэтому вызывается перед каждым ответом."""
        while True:
            if self.stage == 1:
                pair = self.stage1_pair()
                if pair:
                    return pair
                self.start_stage(2)
            elif self.stage == 2:
                pair = self.staged_pair(2, 1, config.CHECK_AFTER_STAGE2, self.stage2_pair)
                if pair:
                    return pair
                self.start_stage3()
            elif self.stage == 3:
                pair = self.staged_pair(3, 2, config.CHECK_AFTER_STAGE3, self.stage3_pair)
                if pair:
                    return pair
                self.stage = FINISHED
            else:
                return None

    def staged_pair(self, stage, check, check_after, regular):
        """Проверочная пара после check_after-го ответа этапа, иначе обычная. Этап кончился, а
        проверочная не показана — показывается перед следующим этапом."""
        if self.checks[check] is None and self.count[stage] >= check_after:
            pair = self.check_pair(check)
            if pair:
                return pair
        if not self.stage_over:
            pair = regular()
            if pair:
                return pair
            self.stage_over = True
        if self.checks[check] is None:
            return self.check_pair(check)
        return None

    def start_stage(self, stage):
        self.stage = stage
        self.stage_over = False

    def stage1_pair(self):
        for x, y in self.plan:
            if frozenset((x, y)) in self.plan_done:
                continue
            pool_x, pool_y = self.type_pool(x), self.type_pool(y)
            if pool_x and pool_y:
                return self.make_pair(pool_x, pool_y, PAIR, self.rng())
        return None

    def stage2_pair(self):
        scores = self.types.scores()
        ranked = [t for t in self.ranked_types() if self.type_pool(t)]
        rng = self.rng()
        pair = self.pick_neighbours(ranked, scores, self.type_pair_seen, rng)
        if pair is None:
            return None
        return self.make_pair(self.type_pool(pair[0]), self.type_pool(pair[1]), PAIR, rng)

    def check_pair(self, check):
        """Повтор самой решительной пары с выбором (этап 1 или 3), стороны меняются местами (5.7).

        Решительная — с наибольшей разницей текущих счетов сторон: там честный ответ не меняется,
        а случайный совпадает с прошлым лишь в половине случаев. При равенстве — выбор по seed.
        На этапе-источнике выбора не было (везде «Не могу выбрать») — любая прошлая пара с выбором,
        чтобы длина не стала меньше 20. Выбора не было вовсе — проверка пропускается.
        """
        source_stage = 1 if check == 1 else 3
        with_choice = [s for s in self.history if s.kind in (PAIR, CONTROL) and s.choice != NONE]
        eligible = [s for s in with_choice if s.stage == source_stage] or with_choice
        if not eligible:
            self.checks[check] = "skipped"
            return None
        type_scores, area_scores = self.types.scores(), self.areas.scores()

        def gap(s):
            if s.stage == 3 and s.a.area_code and s.b.area_code:
                return round(abs(area_scores[s.a.area_code] - area_scores[s.b.area_code]), 9)
            return round(abs(type_scores[s.a.type_code] - type_scores[s.b.type_code]), 9)

        widest = max(gap(s) for s in eligible)
        s = self.rng().choice([s for s in eligible if gap(s) == widest])
        return Pair(a=s.b.id, b=s.a.id, kind=CHECK, prompt=self.prompt())

    # ----- этап 3 -----

    def start_stage3(self):
        self.start_stage(3)
        ranked = self.ranked_types()
        strong = self.strong_raw()
        basis = strong if 1 <= len(strong) <= config.MAX_STRONG else ranked[:config.MAX_STRONG]
        basis = list(basis)
        candidates = [a for t in basis for a in self.bank.type_areas.get(t, []) if self.area_pool(a)]
        for t in ranked:  # мало кандидатов — области следующего по счёту типа
            if len(candidates) >= config.MIN_CANDIDATES:
                break
            if t not in basis:
                basis.append(t)
                candidates += [a for a in self.bank.type_areas.get(t, []) if self.area_pool(a)]
        self.basis, self.candidates = basis, candidates

    def coverage(self):
        if len(self.candidates) > config.MANY_CANDIDATES:
            return config.AREA_COVERAGE_MANY
        return config.AREA_COVERAGE

    def coverage_done(self):
        need = self.coverage()
        return all(self.shows[a] >= need or not self.area_pool(a) for a in self.candidates)

    def top_areas(self):
        """Подходящие области (6.1) — только области сильных типов.

        Сначала лучшая показанная область каждого сильного типа (по убыванию счёта) — эти всегда.
        Потом добор по счёту среди остальных областей сильных типов: пока областей меньше
        TOP_AREAS_MIN — без условий, дальше — со счётом не ниже «лучшая − AREA_GAP». Всего не больше
        TOP_AREAS_MAX. Области несильных типов (чужие из контрольных пар) сюда не попадают: контрольная
        пара только проверяет, не ошиблись ли этапы 1–2. Сильных типов нет (или больше трёх) —
        кандидаты по счёту: результат всё равно unclear, набор нужен только для остановки этапа 3.
        """
        scores = self.areas.scores()
        shown = [a for a in self.candidates if self.areas.seen[a]]
        ranked = sorted(shown, key=lambda a: (-scores[a], self.candidates.index(a)))
        strong = self.strong_raw()
        if 1 <= len(strong) <= config.MAX_STRONG:
            ranked = [a for a in ranked if self.bank.area_type[a] in strong]
            top = []
            for t in strong:
                best_of_type = next((a for a in ranked if self.bank.area_type[a] == t), None)
                if best_of_type:
                    top.append(best_of_type)
            top.sort(key=ranked.index)
        else:
            top = []
        if not ranked:
            return []
        top = top[:config.TOP_AREAS_MAX]
        best = scores[ranked[0]]
        for a in ranked:
            if len(top) >= config.TOP_AREAS_MAX:
                break
            if a in top:
                continue
            if len(top) < config.TOP_AREAS_MIN or scores[a] >= best - config.AREA_GAP - EPS:
                top.append(a)
        return top

    def stage3_pair(self):
        question = self.count[3] + 1
        if question in config.CONTROL_AT:
            pair = self.control_pair()
            if pair:
                return pair
        pairable = [a for a in self.candidates if self.area_pool(a)]
        if len(pairable) < 2:
            return None
        rng = self.rng()
        if not self.coverage_done():
            pair = self.coverage_pair(pairable, rng)
            if pair:
                return self.make_pair(self.area_pool(pair[0]), self.area_pool(pair[1]), PAIR, rng)
        scores = self.areas.scores()
        ranked = sorted(pairable, key=lambda a: (-scores[a], self.candidates.index(a)))
        pair = self.pick_neighbours(ranked, scores, self.area_pair_seen, rng)
        if pair is None:
            return None
        return self.make_pair(self.area_pool(pair[0]), self.area_pool(pair[1]), PAIR, rng)

    def coverage_pair(self, pairable, rng):
        """Две наименее показанные области; при равенстве — разных типов, дальше по seed (5.6)."""
        options = [
            (x, y) for i, x in enumerate(pairable) for y in pairable[i + 1:]
            if self.area_pair_seen[frozenset((x, y))] < config.PAIR_REPEAT_MAX
        ]
        if not options:
            return None

        def key(pair):
            x, y = pair
            same_type = self.bank.area_type[x] == self.bank.area_type[y]
            return (tuple(sorted((self.shows[x], self.shows[y]))), same_type)

        best = min(key(p) for p in options)
        return rng.choice([p for p in options if key(p) == best])

    def control_pair(self):
        """Лучшая область против наименее показанной области лучшего несильного типа (5.6)."""
        scores = self.areas.scores()
        pairable = [a for a in self.candidates if self.area_pool(a)]
        if not pairable:
            return None
        best = max(pairable, key=lambda a: (scores[a], -self.candidates.index(a)))
        rng = self.rng()
        for t in self.ranked_types():
            if t in self.basis:
                continue
            outside = [
                a for a in self.bank.type_areas.get(t, [])
                if a not in self.candidates and self.area_pool(a)
            ]
            if outside:
                fewest = min(self.areas.seen[a] for a in outside)
                stranger = rng.choice([a for a in outside if self.areas.seen[a] == fewest])
                return self.make_pair(self.area_pool(best), self.area_pool(stranger), CONTROL, rng)
        return None

    # ----- учёт ответа -----

    def apply(self, answer):
        """Учитывает ответ. Ответ на удалённое или выключенное занятие пропускается."""
        a, b = self.bank.items.get(answer.get("a")), self.bank.items.get(answer.get("b"))
        for item in (a, b):
            if item:
                self.used.add(item.id)
        choice = answer.get("choice")
        kind = answer.get("kind", PAIR)
        if a is None or b is None or choice not in (A, B, NONE) or kind not in (PAIR, CONTROL, CHECK):
            return
        step = Step(a=a, b=b, choice=choice, kind=kind, stage=self.stage, ms=answer.get("ms"))
        if kind == CHECK:
            self.apply_check(step)
        else:
            self.apply_pair(step)
        self.history.append(step)

    def apply_check(self, step):
        check = 1 if self.stage <= 2 else 2
        self.checks[check] = "done"
        original = next(
            (s for s in reversed(self.history)
             if s.kind != CHECK and {s.a.id, s.b.id} == {step.a.id, step.b.id}),
            None,
        )
        if original is None or original.choice == NONE:
            return
        if step.choice == NONE:
            self.contradictions += config.CHECK_NONE_CONTRADICTION
        elif step.chosen().id != original.chosen().id:
            self.contradictions += 1

    def apply_pair(self, step):
        a, b = step.a, step.b
        if a.type_code != b.type_code:
            self.types.add(a.type_code, b.type_code, step.choice)
        both_areas = a.area_code is not None and b.area_code is not None
        if self.stage == 3 and both_areas:
            self.areas.add(a.area_code, b.area_code, step.choice)

        if self.stage == 1:
            self.count[1] += 1
            self.plan_done.add(frozenset((a.type_code, b.type_code)))
            self.type_pair_seen[frozenset((a.type_code, b.type_code))] += 1
        elif self.stage == 2:
            self.count[2] += 1
            self.type_pair_seen[frozenset((a.type_code, b.type_code))] += 1
            self.strong_history.append(frozenset(self.strong_raw()))
            if self.stage2_finished():
                self.stage_over = True
        elif self.stage == 3:
            self.count[3] += 1
            if both_areas:
                self.shows[a.area_code] += 1
                self.shows[b.area_code] += 1
                self.area_pair_seen[frozenset((a.area_code, b.area_code))] += 1
                winner = step.chosen()
                if step.kind == CONTROL and winner and winner.area_code not in self.candidates:
                    self.candidates.append(winner.area_code)  # чужая область выиграла — в кандидаты
            self.top_history.append(frozenset(self.top_areas()))
            if self.stage3_finished():
                self.stage_over = True

    def stage2_finished(self):
        n = self.count[2]
        if n >= config.STAGE2_MAX:
            return True
        last = self.strong_history[-config.STABLE_FOR:]
        return (
            n >= config.STAGE2_MIN
            and len(last) == config.STABLE_FOR
            and 1 <= len(last[-1]) <= config.MAX_STRONG
            and all(s == last[-1] for s in last)
        )

    def stage3_finished(self):
        n = self.count[3]
        if n >= config.STAGE3_MAX:
            return True
        last = self.top_history[-config.STAGE3_STABLE_FOR:]
        return (
            n >= config.STAGE3_MIN
            and self.coverage_done()
            and len(last) == config.STAGE3_STABLE_FOR
            and all(s == last[-1] for s in last)
        )

    # ----- прогресс и результат -----

    def remaining(self):
        """Примерно сколько вопросов осталось (5.9)."""
        checks_left = sum(1 for state in self.checks.values() if state is None)
        if self.stage == 1:
            return (len(self.plan) - self.count[1]) + config.EST2 + config.EST3 + checks_left
        if self.stage == 2:
            return max(config.EST2 - self.count[2], 1) + config.EST3 + checks_left
        if self.stage == 3:
            return max(config.EST3 - self.count[3], 1) + checks_left
        return 0

    def consistency(self):
        """Доля ответов с выбором, совпадающих с итоговым порядком (6.2)."""
        type_scores, area_scores = self.types.scores(), self.areas.scores()
        agree = total = 0
        for s in self.history:
            if s.kind == CHECK or s.choice == NONE:
                continue
            chosen, rejected = s.chosen(), s.rejected()
            if s.stage == 3 and chosen.area_code and rejected.area_code:
                x, y = area_scores[chosen.area_code], area_scores[rejected.area_code]
            elif chosen.type_code != rejected.type_code:
                x, y = type_scores[chosen.type_code], type_scores[rejected.type_code]
            else:
                continue
            total += 1
            agree += x >= y - EPS
        return agree / total if total else 0.0

    def result(self):
        strong = self.strong_raw()
        answered = len(self.history)
        nones = sum(1 for s in self.history if s.choice == NONE)
        times = [s.ms for s in self.history if s.ms is not None]
        median_ms = round(statistics.median(times)) if times else None
        consistency = self.consistency()
        none_share = nones / answered if answered else 0.0
        confidence, reason = assess(len(strong), consistency, self.contradictions, none_share, median_ms)
        unclear = confidence == UNCLEAR
        return Result(
            type_scores={t: percent(s) for t, s in self.types.scores().items()},
            top_types=[] if unclear else strong,
            area_scores={a: percent(self.areas.score(a)) for a in self.bank.areas if self.areas.seen[a]},
            top_areas=[] if unclear else self.top_areas(),
            consistency=round(consistency, 3),
            confidence=confidence,
            reason=reason,
            questions_count=answered,
            contradictions=self.contradictions,
            none_share=round(none_share, 3),
            median_ms=median_ms,
        )


def replay(bank: Bank, seed: int, answers: list[dict]) -> Snapshot:
    """Проигрывает ответы с начала и говорит, что дальше: следующая пара или результат."""
    run = _Run(bank, seed)
    for answer in answers:
        if run.next_pair() is None:
            break  # тест уже закончен, лишние ответы не учитываются
        run.apply(answer)
        run.step += 1
    run.step = len(answers)
    pending = run.next_pair()
    strong = run.strong_raw()
    return Snapshot(
        stage=run.stage,
        pending=pending,
        step=run.step,
        type_scores=run.types.scores(),
        area_scores=run.areas.scores(),
        strong_types=strong if len(strong) <= config.MAX_STRONG else [],
        candidates=list(run.candidates),
        remaining=run.remaining() if pending else 0,
        result=None if pending else run.result(),
    )


def progress(answered, remaining):
    """Доля пройденного 0–1 (5.9). Что полоса не уезжает назад, следит services (progress_max)."""
    total = answered + remaining
    return answered / total if total else 1.0
