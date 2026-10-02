"""Логика теста без HTTP: подсчёт баллов, топ типов, подходящие области.

Здесь нет request и шаблонов, поэтому эти функции легко проверять тестами.
"""
from collections import defaultdict

from django.db.models import Count, Q

from apps.catalog.models import Direction, Program

from .models import InterestArea, InterestType

# Варианты ответа: (баллы, подпись). Порядок = порядок кнопок на странице.
CHOICES = [(2, "Нравится"), (1, "Всё равно"), (0, "Не нравится")]
MAX_POINTS = max(points for points, _ in CHOICES)

SESSION_KEY = "quiz_scores"

# Порядок типов при равных баллах (как в админке и фикстуре)
TYPE_ORDER = ["realistic", "investigative", "artistic", "social", "enterprising", "conventional"]


def read_answers(data, questions):
    """Достаёт ответы из формы. Возвращает ({id вопроса: баллы}, сколько пропущено)."""
    valid = {str(points) for points, _ in CHOICES}
    answers, missing = {}, 0
    for question in questions:
        raw = data.get(f"q_{question.id}")
        if raw in valid:
            answers[question.id] = int(raw)
        else:
            missing += 1
    return answers, missing


def calculate_scores(questions, answers):
    """Баллы по каждому типу в процентах от максимума: {"investigative": 88, "realistic": 63, ...}."""
    got = defaultdict(int)
    possible = defaultdict(int)
    for question in questions:
        code = question.interest_type.code
        got[code] += answers.get(question.id, 0)
        possible[code] += MAX_POINTS
    return {code: round(got[code] * 100 / possible[code]) for code in possible}


def ranked_types(scores):
    """Все типы от большего балла к меньшему. При равенстве — по порядку в админке."""
    types = list(InterestType.objects.all())
    for t in types:
        t.score = scores.get(t.code, 0)
    return sorted(types, key=lambda t: (-t.score, t.order))


def areas_for(codes):
    """Области, связанные с типами codes. Выше те, что совпали с большим числом типов."""
    areas = (
        InterestArea.objects
        .filter(interest_types__code__in=codes)
        .select_related("main_type")  # для area.type_code без лишнего запроса на каждую область
        .annotate(matches=Count("interest_types"))  # считаются только совпавшие типы
        .order_by("-matches", "name")
    )
    for area in areas:
        # Направления из нашей базы, которые входят в эту область
        area.directions = (
            Direction.objects
            .filter(area.direction_filter())
            .annotate(programs_count=Count("programs"))
            .order_by("code")
        )
    return areas


def get_scores(request):
    """Последний результат: у пользователя — из базы, у гостя — из сессии."""
    if request.user.is_authenticated:
        latest = request.user.quiz_results.first()  # ordering = -created_at
        if latest:
            return latest.scores
    return request.session.get(SESSION_KEY)


def result_context(scores):
    """Всё для показа результата: все типы, топ-2 и подходящие области."""
    types = ranked_types(scores)
    top = types[:2]
    return {
        "types": types,
        "top": top,
        "areas": areas_for([t.code for t in top]),
    }


def promising_direction(user, areas):
    """«Самое перспективное направление» для профиля.

    1) Первое направление из подходящих областей, по которому есть программы
       в лайкнутых вузах, — вместе с этими программами.
    2) Если таких нет — первое подходящее направление, по которому вообще есть программы.
    Возвращает (направление или None, список программ в лайкнутых вузах).
    """
    liked_programs = Program.objects.filter(university__favorites__user=user).select_related("university")
    for area in areas:
        for direction in area.directions:
            programs = list(liked_programs.filter(direction=direction))
            if programs:
                return direction, programs
    for area in areas:
        for direction in area.directions:
            if direction.programs_count:
                return direction, []
    return None, []


def _areas_filter(areas, prefix):
    """Одно условие «направление входит хотя бы в одну из областей»."""
    q = Q()
    for area in areas:
        q |= area.direction_filter(prefix)
    return q


def personalize_feed(universities, scores, per_card=3):
    """Лента по результату теста.

    Вузы с программами в подходящих направлениях идут выше (чем больше таких
    программ, тем выше), остальные остаются ниже. Каждому вузу добавляется
    matched_directions — до per_card подходящих направлений для карточки.
    Возвращает (список вузов, ведущие типы).
    """
    top = ranked_types(scores)[:2]
    areas = list(InterestArea.objects.filter(interest_types__code__in=[t.code for t in top]).distinct())
    match_q = _areas_filter(areas, "programs__direction__code")
    if not match_q:  # у областей не указаны группы направлений
        universities = list(universities)
        for u in universities:
            u.matched_directions = []
        return universities, top

    universities = list(
        universities
        .annotate(matched_count=Count("programs", filter=match_q, distinct=True))
        .order_by("-matched_count", "name")
    )

    # Одним запросом берём подходящие программы всех вузов и раскладываем по вузам
    matched = defaultdict(list)
    programs = (
        Program.objects
        .filter(university_id__in=[u.id for u in universities])
        .filter(_areas_filter(areas, "direction__code"))
        .select_related("direction")
        .order_by("direction__code")
    )
    for program in programs:
        directions = matched[program.university_id]
        if program.direction not in directions and len(directions) < per_card:
            directions.append(program.direction)

    for u in universities:
        u.matched_directions = matched.get(u.id, [])
    return universities, top


def main_type_code(scores):
    """Код главного типа ('investigative' и т. п.) или None. Без запросов к базе."""
    if not scores:
        return None
    order = {code: i for i, code in enumerate(TYPE_ORDER)}
    return min(scores, key=lambda code: (-scores[code], order.get(code, 99)))


# ---------- Области вузов и программ (цвет по типу, визуальный план v3) ----------

def all_areas():
    """Все области с их типом. Один запрос; дальше сопоставление идёт в Python."""
    return list(InterestArea.objects.select_related("main_type").order_by("pk"))


def area_for_direction(direction_code, areas):
    """Первая область, в которую входит направление, или None."""
    for area in areas:
        if area.matches_code(direction_code):
            return area
    return None


def top_areas(direction_codes, areas, n=2):
    """Области, по которым больше всего программ. direction_codes — коды направлений программ.

    Возвращает [{"code", "name", "type_code", "programs_count"}, …], до n штук (n=None — все).
    """
    counted = []
    for area in areas:
        count = sum(1 for code in direction_codes if area.matches_code(code))
        if count:
            counted.append((count, area))
    counted.sort(key=lambda item: (-item[0], item[1].name))
    return [
        {"code": a.code, "name": a.name, "type_code": a.type_code, "programs_count": c}
        for c, a in counted[:n]
    ]


def university_areas(university, n=2):
    """Главные области одного вуза (страница вуза: метки и фигуры)."""
    codes = list(university.programs.values_list("direction__code", flat=True))
    return top_areas(codes, all_areas(), n)


def attach_areas(universities, n=3):
    """Каждому вузу из списка добавляет .areas — метки для карточки. Один запрос на всех."""
    areas = all_areas()
    codes = defaultdict(list)
    for uni_id, code in Program.objects.filter(
        university_id__in=[u.id for u in universities]
    ).values_list("university_id", "direction__code"):
        codes[uni_id].append(code)
    for u in universities:
        u.areas = top_areas(codes[u.id], areas, n)
    return universities


def result_area_codes(scores):
    """Коды областей для фигур на страницах после теста (результат, лента, профиль)."""
    if not scores:
        return []
    top = [t.code for t in ranked_types(scores)[:2]]
    # Только области, чей главный тип — один из двух ведущих (фигуры того же цвета, что и тип)
    rows = InterestArea.objects.filter(main_type__code__in=top).values_list("code", "main_type__code")
    # Сначала области первого типа, потом второго; внутри типа — порядок в базе
    rows = sorted(rows.order_by("pk"), key=lambda row: top.index(row[1]))
    return [code for code, _ in rows]


def featured_program(university, scores=None):
    """Выделенная карточка ленты: лучшая подходящая программа вуза и её мини-график.

    Подходящая = из областей результата теста (если тест пройден). Среди них
    выше та, у которой больше лет с баллами (чтобы был график), потом — свежий балл.
    """
    from apps.scores.services import MINI, score_chart  # здесь, чтобы не было циклического импорта

    areas = all_areas()
    programs = list(university.programs.select_related("direction").prefetch_related("scores"))
    if not programs:
        return None

    if scores:
        top = [t.code for t in ranked_types(scores)[:2]]
        wanted = list(InterestArea.objects.filter(interest_types__code__in=top).distinct())
        matching = [p for p in programs if any(a.matches_code(p.direction.code) for a in wanted)]
        programs = matching or programs

    def rank(p):
        with_score = [s for s in p.scores.all() if s.score is not None]
        years = {s.year for s in with_score}
        return (-len(years), -max(years, default=0), p.name)

    best = min(programs, key=rank)
    area = area_for_direction(best.direction.code, areas)
    return {
        "program": best,
        "type_code": area.type_code if area else None,
        "area": area,
        "chart": score_chart(best.scores.all(), size=MINI),
    }
