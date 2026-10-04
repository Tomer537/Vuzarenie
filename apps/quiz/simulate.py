"""Виртуальные школьники для симуляции теста (план адаптивного теста, 12.2). Без базы: банк передаётся.

Персонаж — насколько нравится каждая из 16 областей (u от 0 до 1). Тип для общих занятий нравится на
0.5 · max + 0.5 · среднее по его областям. На пару с разницей d = u_a − u_b персонаж отвечает:
«Не могу выбрать» с вероятностью 15%, если |d| < 0.2, иначе 3%; иначе A с вероятностью 1 / (1 + e^(−d / 0.15)).
"""
import math
import random
import statistics
from dataclasses import dataclass, field

from .engine import CLEAR, UNCLEAR, replay

NONE_CLOSE, NONE_FAR, CLOSE = 0.15, 0.03, 0.2
TEMPERATURE = 0.15
SLOW_MS, FAST_MS, LEFT_MS = 2500, 500, 2000


@dataclass
class Persona:
    """Один виртуальный школьник. mode: "utility" — по симпатиям, "coin" — 50 на 50, "left" — всегда A."""

    u: dict = field(default_factory=dict)
    mode: str = "utility"
    ms: int = SLOW_MS
    target_types: list = field(default_factory=list)  # для проверки целей
    target_area: str | None = None


def type_liking(u, bank, type_code):
    values = [u[a] for a in bank.type_areas[type_code]]
    return 0.5 * max(values) + 0.5 * sum(values) / len(values)


def liking(u, bank, item):
    return u[item.area_code] if item.area_code else type_liking(u, bank, item.type_code)


def answer(persona, bank, pair, rng):
    """Выбор и время ответа персонажа на пару."""
    ms = max(150, round(rng.gauss(persona.ms, persona.ms * 0.25)))
    if persona.mode == "left":
        return "a", ms
    if persona.mode == "coin":
        return rng.choice("ab"), ms
    d = liking(persona.u, bank, bank.items[pair.a]) - liking(persona.u, bank, bank.items[pair.b])
    if rng.random() < (NONE_CLOSE if abs(d) < CLOSE else NONE_FAR):
        return "none", ms
    return ("a" if rng.random() < 1 / (1 + math.exp(-d / TEMPERATURE)) else "b"), ms


def play(bank, seed, persona, rng):
    """Одно прохождение через replay, как на сайте. Возвращает (последний Snapshot, ответы, этапы ответов)."""
    answers, stages = [], []
    while True:
        snap = replay(bank, seed, answers)
        if snap.pending is None:
            return snap, answers, stages
        choice, ms = answer(persona, bank, snap.pending, rng)
        stages.append((snap.stage, snap.pending.kind))
        answers.append({"a": snap.pending.a, "b": snap.pending.b, "choice": choice,
                        "kind": snap.pending.kind, "ms": ms})


# ---------- Персонажи 12.2 ----------

def _base(bank, rng, low=0.1, high=0.3):
    return {a: rng.uniform(low, high) for a in bank.areas}


def one_type(bank, rng, i):
    t = bank.types[i % len(bank.types)]
    u = _base(bank, rng)
    for a in bank.type_areas[t]:
        u[a] = 0.9
    return Persona(u=u, target_types=[t])


def two_types(bank, rng, i):
    ts = rng.sample(bank.types, 2)
    u = _base(bank, rng)
    for t in ts:
        for a in bank.type_areas[t]:
            u[a] = 0.85
    return Persona(u=u, target_types=ts)


def one_area(bank, rng, i):
    area = bank.areas[i % len(bank.areas)]
    t = bank.area_type[area]
    u = _base(bank, rng)
    for a in bank.type_areas[t]:
        u[a] = 0.5
    u[area] = 1.0
    return Persona(u=u, target_types=[t], target_area=area)


def flat(bank, rng, i):
    return Persona(u=_base(bank, rng, 0.5, 0.7))


def coin_fast(bank, rng, i):
    return Persona(mode="coin", ms=FAST_MS)


def coin_slow(bank, rng, i):
    return Persona(mode="coin", ms=SLOW_MS)


def always_left(bank, rng, i):
    return Persona(mode="left", ms=LEFT_MS)


def _share(flags):
    return sum(flags) / len(flags) if flags else 0.0


def _first_area_of_type(r, p, bank):
    return bool(r.top_areas) and bank.area_type[r.top_areas[0]] == p.target_types[0]


# (ключ, название, фабрика, [(цель, функция (result, persona, bank) → bool, порог, "≥" или "≤")])
PERSONAS = [
    ("one_type", "Один тип", one_type, [
        ("тип в top_types", lambda r, p, b: p.target_types[0] in r.top_types, 0.95, "≥"),
        ("тип первым", lambda r, p, b: r.top_types[:1] == p.target_types, 0.90, "≥"),
        ("clear", lambda r, p, b: r.confidence == CLEAR, 0.80, "≥"),
        ("его область первой в top_areas", _first_area_of_type, 0.80, "≥"),
    ]),
    ("two_types", "Два типа", two_types, [
        ("оба в top_types", lambda r, p, b: set(p.target_types) <= set(r.top_types), 0.80, "≥"),
    ]),
    ("one_area", "Одна область", one_area, [
        ("область в top_areas", lambda r, p, b: p.target_area in r.top_areas, 0.85, "≥"),
    ]),
    ("flat", "Ровный", flat, [
        ("clear", lambda r, p, b: r.confidence == CLEAR, 0.30, "≤"),
    ]),
    ("coin_fast", "Случайный быстрый", coin_fast, [
        ("unclear", lambda r, p, b: r.confidence == UNCLEAR, 0.95, "≥"),
    ]),
    ("coin_slow", "Случайный медленный", coin_slow, [
        # было ≤ 10%: решение Глеба 04.10.2026, обоснование — план, 13.1
        ("clear", lambda r, p, b: r.confidence == CLEAR, 0.15, "≤"),
    ]),
    ("always_left", "Всегда левый", always_left, [
        ("clear", lambda r, p, b: r.confidence == CLEAR, 0.10, "≤"),
    ]),
]
LENGTH_MEAN = (20, 27)  # «Все вместе»: средняя длина 20–27, максимум ≤ 31


@dataclass
class Row:
    key: str
    name: str
    goals: list          # [(цель, доля, порог, знак, выполнена)]
    lengths: list
    stage2: list         # ответов этапа 2 (без проверочных) — для EST2
    stage3: list
    confidence: dict     # {"clear": доля, …}


def simulate(bank, runs=500, seed=1, only=None):
    """Прогоняет каждого персонажа runs раз. Seed теста у каждого прогона свой, но воспроизводимый."""
    rows = []
    for key, name, factory, goals in PERSONAS:
        if only and key not in only:
            continue
        rng = random.Random(f"{seed}:{key}")
        results, lengths, stage2, stage3 = [], [], [], []
        for i in range(runs):
            persona = factory(bank, rng, i)
            snap, answers, stages = play(bank, rng.randrange(10**9), persona, rng)
            results.append((snap.result, persona))
            lengths.append(len(answers))
            stage2.append(sum(1 for s, k in stages if s == 2 and k != "check"))
            stage3.append(sum(1 for s, k in stages if s == 3 and k != "check"))
        checked = []
        for goal, test, threshold, sign in goals:
            share = _share([test(r, p, bank) for r, p in results])
            ok = share >= threshold if sign == "≥" else share <= threshold
            checked.append((goal, share, threshold, sign, ok))
        confidence = {c: _share([r.confidence == c for r, _ in results]) for c in ("clear", "mixed", "unclear")}
        rows.append(Row(key, name, checked, lengths, stage2, stage3, confidence))
    return rows


def summary(rows):
    """Средняя и максимальная длина по всем, средние длины этапов 2 и 3."""
    lengths = [n for row in rows for n in row.lengths]
    return {
        "mean": statistics.mean(lengths),
        "max": max(lengths),
        "min": min(lengths),
        "est2": statistics.mean(n for row in rows for n in row.stage2),
        "est3": statistics.mean(n for row in rows for n in row.stage3),
    }
