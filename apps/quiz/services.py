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
