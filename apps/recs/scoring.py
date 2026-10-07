"""Счёт программ и вузов по профилю интересов (план, 4.3–4.7, 5, 6, 7).

Шансы не считаем сами: группу (надёжно / реально / …) и запас даёт podbor.services.evaluate,
здесь они превращаются в досягаемость; сила программы — по её проходному и уровню вуза.
Все числа — из weights.py.

item — словарь из evaluate (как карточка подбора). annotate (его вызывают rank_items
и evaluate_programs) дописывает в него match, score, interest_match и причины из профиля.
"""
import math

from apps.podbor import services as podbor_services
from apps.quiz import services as quiz_services
from apps.scores.models import PassingScore, ProgramSubject

from . import weights


# ---------- Одна программа ----------

def match(program, profile):
    """Насколько программа совпадает с человеком (план, 4.3). Исключённая область — 0."""
    area = profile.area_for(program.direction.code)
    if area is not None and area.excluded:
        return 0.0
    value = area.weight if area else 0.0
    if similar_saved(program, profile):
        value += weights.BONUS_SAME_DIRECTION
    if program.university_id in profile.liked_university_ids:
        value += weights.BONUS_LIKED_UNIVERSITY
    city = profile.prefs.get("city")
    if city and program.university.city == city:
        value += weights.BONUS_CITY
    return value


def reach(diff):
    """Досягаемость по запасу: плавная кривая вокруг +3 (weights, 4.4). +10 → 0.91, +5 → 0.66, 0 → 0.27."""
    return 1 / (1 + math.exp(-(diff - weights.REACH_CENTER) / weights.REACH_WIDTH))


def similar_saved(program, profile):
    """Вуз сохранённой программы того же направления (код), кроме самой этой программы, или None.

    Сначала другой вуз («то же, но в другом месте»), потом тот же: раньше бонус получали только другие
    вузы, и вуз, где человек уже сохранил программу, проигрывал всем остальным по этому направлению.
    """
    saved_here = profile.saved_by_direction.get(program.direction_id, [])
    others = [name for university_id, name in saved_here if university_id != program.university_id]
    if others:
        return others[0]
    same = [name for university_id, name in saved_here if university_id == program.university_id]
    # своя программа в списке не считается: у неё самой «похожей на сохранённое» нет
    if len(same) > (1 if program.id in profile.saved_program_ids else 0):
        return same[0]
    return None


def chance_factor(item, profile):
    """Насколько реально поступить (план, 4.4): по запасу — плавно, без ступенек групп.

    Баллы не введены — 1 (у программы без проходных — REACH_NO_DATA). Дороже потолка цены — ещё × 0.6.
    """
    group = item["group"]
    if not profile.has_exams:
        factor = 1.0 if has_passing(item) else weights.REACH_NO_DATA
    elif group == "unfit":
        factor = weights.REACH_UNFIT
    elif group == "dvi":
        factor = weights.REACH_DVI  # запас без ДВИ ничего не говорит: всё решает испытание
    elif item["diff"] is not None:
        factor = reach(item["diff"])
    else:
        factor = reach(estimated_diff(item, profile)) * weights.REACH_UNKNOWN_DISCOUNT
    if paid_only(item, profile):
        factor *= weights.PAID_ONLY_FACTOR  # пройти можно только на платное, а человеку подходит и бюджет
    if item["over_budget"]:
        factor *= weights.OVER_BUDGET_FACTOR
    return factor


def estimated_diff(item, profile):
    """Запас, когда проходных у программы нет: (средний из трёх лучших баллов − уровень вуза) × 3.
    Уровня нет и у вуза — медиана базы. Грубо, поэтому в chance_factor ещё скидка за неуверенность."""
    best = sorted(profile.exams["scores"].values(), reverse=True)[:3]
    index = level_index(profile)
    expected = index["universities"].get(item["university"].id, index["median"])
    return (sum(best) / len(best) - expected) * 3


def level_index(profile):
    """Уровни из базы, один раз за профиль: {"programs": {id: на испытание}, "universities": {id: медиана},
    "median": медиана всех программ}. Проходной — последний год, бюджет, а нет его — платное.
    Два запроса на все программы сразу."""
    cached = getattr(profile, "_levels", None)
    if cached is not None:
        return cached
    latest = {}  # программа → (бюджет ли, год, балл, вуз)
    rows = PassingScore.objects.filter(score__isnull=False).values_list(
        "program_id", "program__university_id", "place_type", "year", "score")
    for program_id, university_id, place_type, year, value in rows:
        key = (place_type == "budget", year, value, university_id)
        if program_id not in latest or key[:2] > latest[program_id][:2]:
            latest[program_id] = key
    slots = {}
    for program_id, group, subject_id in ProgramSubject.objects.values_list("program_id", "choice_group", "subject_id"):
        slots.setdefault(program_id, set()).add(group if group is not None else ("required", subject_id))

    programs, by_university = {}, {}
    for program_id, (_, _, value, university_id) in latest.items():
        if program_id in slots:
            programs[program_id] = min(value / len(slots[program_id]), weights.LEVEL_MAX)
            by_university.setdefault(university_id, []).append(programs[program_id])
    profile._levels = {
        "programs": programs,
        "universities": {u: _median(values) for u, values in by_university.items()},
        "median": _median(list(programs.values())) if programs else weights.LEVEL_PIVOT,
    }
    return profile._levels


def _median(values):
    values = sorted(values)
    middle = len(values) // 2
    return values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def paid_only(item, profile):
    """Баллы введены, подходят «бюджет и платное», а пройти можно только на платное."""
    place = item["place"]
    return bool(profile.has_exams and profile.prefs["place"] == "any" and place and place["place_type"] == "paid")


def level(item, profile):
    """Уровень программы (план, 4.5): 30% — её проходной на испытание, 70% — медиана её вуза.
    Пройти можно только на платное — своя часть по платному проходному.
    Нет своего — уровень вуза; нет и у вуза — медиана базы."""
    index = level_index(profile)
    own = index["programs"].get(item["program"].id)
    if paid_only(item, profile):
        own = passing_per_exam(item, place=item["place"])  # порог для человека — платный проходной
    university = index["universities"].get(item["university"].id)
    if own is None and university is None:
        return index["median"]
    if own is None:
        return university
    if university is None:
        return own
    share = weights.LEVEL_UNIVERSITY_SHARE
    return (1 - share) * own + share * university


def strength(item, profile):
    """Сила программы: e^((уровень − опора) / шаг). Чем выше проходной, тем сильнее, без потолка."""
    return math.exp((level(item, profile) - weights.LEVEL_PIVOT) / weights.LEVEL_STEP)


def score(item, profile):
    """Итоговый счёт: (база + match)² × досягаемость × сила (план, 4.6).

    Интересы решают в первую очередь, а среди одинаково интересных выше та программа, что сильнее
    и куда реально пройти: у сильного абитуриента наверху сильные вузы, у среднего — те, куда он проходит.
    Программа исключённой области получает 0 — так она всегда внизу, но не пропадает (план, 4.3).
    """
    area = profile.area_for(item["program"].direction.code)
    if area is not None and area.excluded:
        return 0.0
    interest = (weights.SCORE_BASE + match(item["program"], profile)) ** weights.INTEREST_POWER
    power = strength(item, profile)
    if profile.has_exams and item["group"] == "unfit":
        power = min(power, 1.0)  # куда не подходят предметы, сила вуза не поднимает: такие всегда внизу
    return interest * chance_factor(item, profile) * power


def has_passing(item):
    """Есть ли у программы проходные баллы хотя бы за один год."""
    return item["chart"]["latest"] is not None


def annotate(item, profile):
    """Дописывает в item всё, что зависит от человека. Повторный вызов ничего не удваивает.

      match, score     — план, 4.3 и 4.6;
      interest_match   — match не меньше порога (то же имя и тип bool, что раньше);
      marked           — область программы отмечена («Мои области»): только для подложки, на счёт не влияет;
      reasons, notes   — сначала причины из профиля (план, 7), потом строки evaluate о шансах.
    """
    item["match"] = match(item["program"], profile)
    item["score"] = score(item, profile)
    item["interest_match"] = item["match"] >= weights.MATCH_THRESHOLD
    item["marked"] = is_marked(item, profile)
    base_reasons = item.setdefault("chance_reasons", item["reasons"])
    base_notes = item.setdefault("chance_notes", item["notes"])
    personal = reasons_for(item, profile)
    item["reasons"] = personal + base_reasons
    item["notes"] = personal + base_notes
    return item


def exam_slots(program):
    """Сколько испытаний складывается в проходной: обязательные предметы и по одному из каждой группы
    «на выбор» (ДВИ тоже). Предметы не указаны — None. program — с prefetch subjects."""
    slots = {s.choice_group if s.choice_group is not None else ("required", s.subject_id)
             for s in program.subjects.all()}
    return len(slots) or None


def passing_per_exam(item, place=None):
    """Проходной на одно испытание: 302 за три экзамена — 100.7. Так сравниваются программы с тремя
    и с четырьмя испытаниями. Бюджетный, а нет его — платный: от человека и его фильтров не зависит
    (place — посчитать по этому типу мест). Нет проходного или предметов — None."""
    if place is None:
        place = next((p for p in (item["budget"], item["paid"]) if p and p["score"]), None)
    elif not place["score"]:
        place = None
    slots = exam_slots(item["program"])
    if place is None or not slots:
        return None
    return min(place["score"] / slots, weights.LEVEL_MAX)


def strength_order(item, profile):
    """Порядок программ с одинаковым счётом: «самая сильная программа, куда вы проходите».

    Баллы введены, запас известен:
      надёжно (запас от +10) — по возрастанию запаса: +10, +11… — выше проходной, а чем ниже, тем он меньше;
        большой запас (+40) — это слабая для вас программа, она внизу;
      реально, мечта, не хватает — сначала ближе к «надёжно»: +9 раньше −5, −6 раньше −20.
    Баллов нет (или запас не посчитать) — по проходному на одно испытание, высокий первым;
    программы без проходных — после всех.
    """
    diff = item["diff"]
    if profile.has_exams and diff is not None:
        return (0, diff if item["group"] == "safe" else -diff)
    per_exam = passing_per_exam(item)
    return (1, -per_exam) if per_exam is not None else (2, 0)


def rank_items(items, profile):
    """Программы по счёту. При равенстве: с проходными выше, потом strength_order, потом название."""
    for item in items:
        annotate(item, profile)
    return sorted(items, key=lambda i: (
        -i["score"],
        not has_passing(i),
        strength_order(i, profile),
        i["university"].name,
        i["program"].name,
    ))


def diversify(items):
    """Разнообразие для списков подбора (план, 4.6): k-я по счёту программа вуза — × 0.9^k, но не ниже × 0.6.

    items уже отсортированы (rank_items). Возвращает новый порядок; счёт программ не меняется,
    порядок программ одного вуза — тоже. Счёт для порядка — в item["rank_score"].
    """
    seen = {}
    for item in items:
        k = seen.get(item["university"].id, 0)
        seen[item["university"].id] = k + 1
        penalty = max(weights.DIVERSITY_SAME_UNIVERSITY ** k, weights.DIVERSITY_FLOOR)
        item["rank_score"] = item["score"] * penalty
    order = {id(item): n for n, item in enumerate(items)}
    return sorted(items, key=lambda i: (-i["rank_score"], order[id(i)]))


def evaluate_programs(profile, programs=None):
    """Все программы (или programs) с шансами и счётом, лучшие первыми.

    Без запроса на каждую программу: programs_queryset() подтягивает вузы, направления,
    проходные и предметы заранее. Места и потолок цены — из сохранённых предпочтений.
    """
    if programs is None:
        programs = podbor_services.programs_queryset()
    place, max_fee = profile.prefs["place"], profile.prefs["max_fee"]
    items = [
        podbor_services.evaluate(p, profile.exams, profile.all_areas, place, max_fee)
        for p in programs
    ]
    return rank_items(items, profile)


# ---------- Вузы ----------

def university_score(university_items):
    """Сумма счёта трёх лучших программ вуза (план, 4.7). Items уже со счётом."""
    best = sorted((i["score"] for i in university_items), reverse=True)
    return sum(best[:weights.UNIVERSITY_TOP_PROGRAMS])


def university_level(university_items):
    """Уровень вуза: медиана проходного на одно испытание по его программам. Нет данных — None."""
    values = [v for v in map(passing_per_exam, university_items) if v is not None]
    return _median(values) if values else None


def rank_universities(universities, items, profile):
    """Вузы по счёту. Каждому дописываются .recs_score, .recs_level и .recs_with_passing.

    items — программы со счётом (evaluate_programs). При равном счёте (и без сигналов совсем) —
    выше уровень вуза (university_level), потом больше программ с проходными, потом название.
    Вуз без проходных уровня не имеет и при равном счёте идёт после вузов с ним.
    """
    by_university = {}
    for item in items:
        by_university.setdefault(item["university"].id, []).append(item)
    for u in universities:
        mine = by_university.get(u.id, [])
        u.recs_score = university_score(mine)
        u.recs_level = university_level(mine)
        u.recs_with_passing = sum(1 for i in mine if has_passing(i))

    def by_level(u):
        return (u.recs_level is None, -(u.recs_level or 0), -u.recs_with_passing, u.name)

    if not profile.has_signals:
        return sorted(universities, key=by_level)
    return sorted(universities, key=lambda u: (-u.recs_score, *by_level(u)))


def is_marked(item, profile):
    """Область программы выбрана человеком («Мои области», profile.interests_on). Единственный признак «выбрано»:
    цвет типа есть у всех (type_class), выбранные получают подложку с рамкой (item["marked"], .is-chosen)."""
    area = profile.area_for(item["program"].direction.code)
    return area is not None and area.code in profile.interests_on


def featured(items, profile=None):
    """Витрина: лучшая по счёту программа с числом проходного. Нет таких — None.

    С profile сначала берём лучшую среди программ отмеченных областей («Мои области»), и только если таких
    нет — лучшую вообще. Без profile — просто лучшую.
    Программы исключённых областей (счёт 0) витриной не бывают: человек сам сказал «не моё».
    items уже отсортированы (evaluate_programs / rank_items), поэтому берём первую подходящую.
    Нет графика (один год) — не повод брать другую программу: плитка остаётся с числом.
    """
    candidates = [i for i in items if has_passing(i) and i["score"] > 0]
    if profile is not None:
        marked = next((i for i in candidates if is_marked(i, profile)), None)
        if marked is not None:
            return marked
    return candidates[0] if candidates else None


def showcase(universities, items, profile):
    """Порядок вузов для ленты и главной и витрина (план, 8; карта кода, Р5).

    Вуз витрины первым (в шаблоне выделенная карточка — это первый вуз и программа витрины),
    остальные — по счёту. Возвращает (вузы, витрина или None).
    """
    ranked = rank_universities(universities, items, profile)
    best = featured(items, profile)
    if best is not None:
        ranked.sort(key=lambda u: u.id != best["university"].id)  # sort устойчивый: остальные по счёту
    return ranked, best


def lead_title(lead_types, type_names):
    """Заголовок «Ваши типы интересов»: все ведущие типы в порядке полос — «Практик, исследователь и творец»."""
    names = [type_names[t] for t in lead_types if t in type_names]
    if not names:
        return ""
    names = [names[0]] + [n.lower() for n in names[1:]]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " и " + names[-1]


# ---------- Цвет на экране: один набор — ведущие типы профиля ----------

def figure_areas(profile):
    """Коды областей для фоновых фигур: «Мои области» в порядке ведущих типов, внутри типа — тяжелее первой.

    figures_for берёт области по порядку и останавливается на трёх типах (не больше трёх цветов,
    визуальный план 1.3) — значит, на фигурах первые три ведущих типа по порядку полос.
    Ведущих типов нет — как раньше: по результату теста, а без теста — пусто (смесь).
    """
    if not profile.lead_types:
        return quiz_services.result_area_codes(profile.quiz_result)
    codes = [c for c in profile.interests_on if profile.areas[c].type_code in profile.lead_types]
    return sorted(codes, key=lambda c: (profile.lead_types.index(profile.areas[c].type_code),
                                        -profile.areas[c].weight))


def is_suitable(item, profile):
    """«Подходящая программа» (план, 5): match не меньше порога и группа не хуже «Мечты»."""
    group_ok = not profile.has_exams or item["group"] in weights.SUITABLE_GROUPS
    return item["match"] >= weights.MATCH_THRESHOLD and group_ok


def university_stats(university, items, profile):
    """Строка избранного вуза: {"in_list": программ в «Моём списке», "suitable": подходящих}."""
    mine = [i for i in items if i["university"].id == university.id]
    return {
        "in_list": sum(1 for i in mine if i["program"].id in profile.saved_program_ids),
        "suitable": sum(1 for i in mine if is_suitable(i, profile)),
    }


# ---------- Профиль: «Мой список» ----------

def order_saved(items, profile):
    """«Мой список»: сначала группа шанса (надёжно → … → не подходят), потом match.

    Баллы не введены — только по match. При равенстве порядок прежний (свежие сверху).
    """
    for item in items:
        annotate(item, profile)

    def chance(item):
        return weights.CHANCE_FACTOR[item["group"]] if profile.has_exams else 0

    return sorted(items, key=lambda i: (-chance(i), -i["match"]))


def saved_hints(profile):
    """Подсказка к «Моему списку»: нет ни одной программы по главному интересу.

    Главный интерес — область с наибольшим весом, если он не меньше MAIN_INTEREST_MIN_WEIGHT.
    """
    candidates = [a for a in profile.areas.values() if not a.excluded]
    if not candidates:
        return []
    main = max(candidates, key=lambda a: a.weight)
    if main.weight >= weights.MAIN_INTEREST_MIN_WEIGHT and main.saved_count == 0:
        return [f"Нет программ по вашей главной области: {main.name}"]
    return []


# ---------- Причины ----------

def reasons_for(item, profile):
    """Причины из профиля для карточки программы (план, 7), не больше двух.

    По порядку: «Отмечено вами» / «По тесту: творец»,
    «В вашем списке N программ этой области»,
    «Похоже на сохранённое: 09.03.01 в МФТИ», «Вуз в избранном». Если есть «Похоже на
    сохранённое» (тот же код направления — точнее), строку про область не показываем.
    Исключённая область — только «Вы исключили эту область».
    """
    program = item["program"]
    area = profile.area_for(program.direction.code)
    if area is not None and area.excluded:
        return list(area.reasons)

    reasons = list(area.reasons) if area else []  # «Отмечено вами» / «По тесту: творец»
    similar = similar_saved(program, profile)
    if similar:
        reasons.append(f"Похоже на сохранённое: {item['direction'].code} в {similar}")
    elif area and area.saved_count and not profile.all_areas_mode:  # про область — не в режиме «все области»
        n = area.saved_count
        word = podbor_services.plural(n, "программа", "программы", "программ")
        reasons.append(f"В вашем списке {n} {word} этой области")
    if program.university_id in profile.liked_university_ids:
        reasons.append("Вуз в избранном")
    return reasons[:weights.MAX_INTEREST_REASONS]


def _chance_reason(item, profile):
    """«Надёжно, +13» — для перспективного направления."""
    if not profile.has_exams or item["diff"] is None:
        return None
    titles = {code: title for code, title, _ in podbor_services.GROUPS}
    if item["group"] not in titles:
        return None
    sign = "+" if item["diff"] > 0 else ""
    return f"{titles[item['group']]}, {sign}{item['diff']}"


# ---------- Перспективное направление ----------

def perspective(items, profile):
    """Перспективное направление (план, 6.3). items — программы со счётом.

    Возвращает {"mode", "direction", "item", "reasons"}:
      look    — «Стоит посмотреть»: лучшее направление, которого ещё нет в «Моём списке»;
      confirm — «Уже в вашем списке»: всё лучшее уже сохранено;
      empty   — сигналов нет или ни у одной программы нет видимой причины из профиля
                (принцип раздела 7): «Пройдите тест или отметьте интересы в подборе»;
      none    — сигналы есть, но подходящих программ в базе нет (план, 6.3, п. 5а).
    """
    if not profile.has_interest_signals:
        return {"mode": "empty", "direction": None, "item": None, "reasons": []}

    # Режим «все области»: области равны, правило 2 не действует — решают причины уровня программы
    by_areas = not profile.all_areas_mode
    if by_areas and not any(area.weight > 0 for area in profile.areas.values()):
        return {"mode": "empty", "direction": None, "item": None, "reasons": []}

    candidates = []  # правила 1–2 плана, 6.3
    for item in items:
        if profile.has_exams and item["group"] in weights.PERSPECTIVE_SKIP_GROUPS:
            continue
        area = profile.area_for(item["program"].direction.code)
        if by_areas and (area is None or area.excluded or area.weight == 0):
            continue
        candidates.append(item)
    if not candidates:
        return {"mode": "none", "direction": None, "item": None, "reasons": []}

    # Только программы с видимой причиной из профиля: совет без причины не показываем (план, 7)
    best = {}  # направление → лучшая программа
    for item in candidates:
        if not reasons_for(item, profile):
            continue
        direction_id = item["program"].direction_id
        if direction_id not in best or item["score"] > best[direction_id]["score"]:
            best[direction_id] = item
    if not best:
        return {"mode": "empty", "direction": None, "item": None, "reasons": []}

    ranked = sorted(best.values(), key=lambda i: (-i["score"], i["direction"].code))
    fresh = [i for i in ranked if i["program"].direction_id not in profile.saved_direction_ids]
    mode, top = ("look", fresh[0]) if fresh else ("confirm", ranked[0])

    # Программа лайкнутого вуза вместо лучшей, если отстаёт меньше чем на 10%
    chosen = top
    if top["university"].id not in profile.liked_university_ids:
        liked = [
            i for i in items
            if i["program"].direction_id == top["program"].direction_id
            and i["university"].id in profile.liked_university_ids
            and not (profile.has_exams and i["group"] in weights.PERSPECTIVE_SKIP_GROUPS)
            and i["score"] >= top["score"] * (1 - weights.PERSPECTIVE_LIKED_GAP)
        ]
        if liked:
            chosen = max(liked, key=lambda i: i["score"])

    # Причины как у карточки (план, 7), потом шанс, «Вуз в избранном» — последней
    liked_reason = "Вуз в избранном"
    reasons = [r for r in reasons_for(chosen, profile) if r != liked_reason]
    reasons.append(_chance_reason(chosen, profile))
    if chosen["university"].id in profile.liked_university_ids:
        reasons.append(liked_reason)
    reasons = [r for r in reasons if r][:weights.PERSPECTIVE_MAX_REASONS]
    return {"mode": mode, "direction": chosen["direction"], "item": chosen, "reasons": reasons}
