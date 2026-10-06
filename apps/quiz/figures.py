"""Фигуры для фона: static/figures/<код области>/<имя>.svg (визуальный план v3, раздел 9).

SVG вставляется в разметку целиком (а не через <img>), иначе не работает currentColor.
"""
import random
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.utils.safestring import mark_safe

FIGURES_DIR = Path(settings.BASE_DIR) / "static" / "figures"

# Плотность по страницам (раздел 9.4): гигантских, обычных на десктопе, на телефоне, характер
DENSITY = {
    "home":       (1, 8, 4, "live"),
    "quiz":       (1, 6, 3, "live"),
    "result":     (1, 8, 4, "live"),
    "feed":       (1, 6, 3, "medium"),
    "podbor":     (1, 6, 3, "medium"),  # как лента
    "exams":      (1, 3, 1, "medium"),  # как вход
    "university": (1, 3, 1, "quiet"),
    "profile":    (0, 3, 1, "quiet"),
    "auth":       (1, 3, 1, "medium"),
    "service":    (0, 3, 1, "quiet"),
    "404":        (1, 4, 2, "live"),
}
# Чередование глубин обычных фигур: «тихие» страницы без ближней глубины
DEPTHS = {
    "live":   ["near", "mid", "far", "mid", "near", "far"],
    "medium": ["mid", "far", "near", "mid"],
    "quiet":  ["mid", "far"],
}
# Цикл плавания в секундах (раздел 9.3), на тихих страницах ×1.3
FLOAT = {"giant": (26, 32), "near": (14, 16), "mid": (16, 19), "far": (19, 22)}
MAX_TYPES = 3  # не больше трёх цветов на экран (раздел 1.3)
# Фигуры 404 (раздел 9.5): (область, имя) — гигантская по порядку предпочтения и обычные «про дорогу»
GIANT_404 = [("design", "compass"), ("history", "map")]
FIGURES_404 = [("history", "map"), ("history", "globe"), ("history", "flag"),
               ("management", "target"), ("history", "hourglass"), ("management", "stairs")]


def read_svg(path):
    """Содержимое SVG-файла, готовое для вставки в шаблон."""
    return mark_safe(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def _load_area(code):
    """Читает фигуры области с диска. Результат кешируется до перезапуска сервера."""
    folder = FIGURES_DIR / code
    if not folder.is_dir():
        return ()
    return tuple(
        (f.stem, f"figures/{code}/{f.name}", read_svg(f))  # путь — для {% static %}
        for f in sorted(folder.glob("*.svg"))
    )


def area_figures(code):
    """Все фигуры одной области: [{"name", "path", "svg"}, …].

    При DEBUG читаем с диска каждый раз, чтобы новые SVG появлялись без перезапуска.
    Словари каждый раз новые: figures_for дописывает в них type_code.
    """
    if settings.DEBUG:
        _load_area.cache_clear()
    return [{"name": n, "path": p, "svg": s} for n, p, s in _load_area(code)]


def figures_for(page, area_codes=None, rng=None):
    """Какие фигуры показать на странице.

    page       — ключ из DENSITY: "home", "feed", "university"…
    area_codes — коды областей (из результата теста, главные области вуза).
                 Пусто — смесь областей, не больше трёх типов.
    Возвращает список словарей:
      name, path, svg — фигура
      depth           — "giant" / "near" / "mid" / "far"
      type_code       — тип области для класса c--<код> (None — нейтральный цвет)
      area            — код области
      slot            — номер слота в шаблоне: 0 — гигантская, дальше 1, 2, 3…
      mobile          — показывать ли на телефоне
      float_dur, float_delay — для CSS-переменных --float-dur и --float-delay (секунды)
    """
    from .models import InterestArea  # здесь: модуль импортируется до загрузки моделей

    rng = rng or random.Random()
    giant_count, count, mobile_count, mood = DENSITY.get(page, DENSITY["service"])
    type_of = dict(InterestArea.objects.values_list("code", "main_type__code"))

    if page == "404":
        # Гигантский компас (или карта, если компаса нет), вокруг — «дорожные» фигуры, всё нейтральное
        pool = _named(GIANT_404)
        others = [p for p in _named(FIGURES_404) if p not in pool[:1]]
        rng.shuffle(others)
        return _place(pool[:1], others[:count], giant_count, mobile_count, mood, rng, neutral=True)

    # Области, по которым есть файлы фигур
    codes = [c for c in (area_codes or []) if area_figures(c)]
    if not codes:
        codes = [c for c in type_of if area_figures(c)]
        rng.shuffle(codes)

    # Не больше трёх типов (цветов) на странице
    chosen, types = [], []
    for code in codes:
        t = type_of.get(code)
        if t not in types and len(types) >= MAX_TYPES:
            continue
        if t not in types:
            types.append(t)
        chosen.append(code)
    if not chosen:
        return []

    # Набираем фигуры по кругу из выбранных областей, без повторов
    pools = {c: rng.sample(area_figures(c), len(area_figures(c))) for c in chosen}
    picked = []
    while len(picked) < giant_count + count and any(pools.values()):
        for code in chosen:
            if pools[code] and len(picked) < giant_count + count:
                fig = pools[code].pop()
                fig["type_code"] = type_of.get(code)
                picked.append((fig, code))

    return _place(picked[:giant_count], picked[giant_count:], giant_count, mobile_count, mood, rng)


PAIR_LAYOUTS = 6  # раскладок фигур пары на странице теста (план дизайна теста v2, 4.2)


def pair_figures(item_a, item_b, number):
    """Фигуры текущей пары на странице теста (план дизайна теста v2, 4 и 8.1).

    item_a, item_b — занятия (QuizItem) из пары, number — номер вопроса.
    Возвращает {"layout": 0–5, "a": [ближняя, средняя], "b": [ближняя, средняя]},
    фигура — {"svg", "type_code", "area_code", "name"}. Фигур нет — пустой список.
    """
    from .models import InterestArea  # здесь: модуль импортируется до загрузки моделей

    areas = list(InterestArea.objects.values_list("id", "code", "main_type_id", "main_type__code"))
    figs_a = _item_figures(item_a, number, areas)
    # Одна и та же фигура с двух сторон не повторяется (оба занятия могут быть из одной области)
    taken = {(f["area_code"], f["name"]) for f in figs_a}
    return {
        "layout": number % PAIR_LAYOUTS,
        "a": figs_a,
        "b": _item_figures(item_b, number, areas, taken),
    }


def _item_figures(item, number, areas, taken=()):
    """Две разные фигуры области занятия; у общего занятия — любой области его типа.

    Выбор зависит только от id занятия и номера вопроса: перезагрузка показывает те же фигуры,
    следующий вопрос — другие. Свой генератор: общий random не трогаем.
    taken — пары (область, имя) фигур, уже занятых другой стороной.
    """
    rng = random.Random(f"{item.pk}:{number}")
    if item.area_id:
        options = [(code, type_code) for pk, code, _, type_code in areas if pk == item.area_id]
    else:
        options = [(code, type_code) for _, code, type_id, type_code in areas if type_id == item.interest_type_id]
    options = [o for o in sorted(options) if area_figures(o[0])]
    if not options:
        return []
    code, type_code = rng.choice(options)
    pool = [f for f in area_figures(code) if (code, f["name"]) not in taken]
    return [
        {"svg": f["svg"], "type_code": type_code, "area_code": code, "name": f["name"]}
        for f in rng.sample(pool, min(2, len(pool)))
    ]


def _named(pairs):
    """[(фигура, область), …] по списку (область, имя); каких файлов нет — пропускаем."""
    result = []
    for code, name in pairs:
        result += [(f, code) for f in area_figures(code) if f["name"] == name]
    return result


def _place(giants, others, giant_count, mobile_count, mood, rng, neutral=False):
    result = []
    slowdown = 1.3 if mood == "quiet" else 1.0
    for fig, code in giants[:giant_count]:
        result.append(_figure(fig, code, "giant", 0, True, slowdown, rng, neutral))
    for i, (fig, code) in enumerate(others):
        depth = DEPTHS[mood][i % len(DEPTHS[mood])]
        result.append(_figure(fig, code, depth, i + 1, i < mobile_count, slowdown, rng, neutral))
    return result


def _figure(fig, code, depth, slot, mobile, slowdown, rng, neutral):
    low, high = FLOAT[depth]
    duration = round(rng.uniform(low, high) * slowdown, 1)
    return {
        **fig,
        "area": code,
        "type_code": None if neutral else fig.get("type_code"),
        "depth": depth,
        "slot": slot,
        "mobile": mobile,
        "float_dur": duration,
        "float_delay": -round(rng.uniform(0, duration), 1),  # отрицательная: фигуры не синхронны
    }
