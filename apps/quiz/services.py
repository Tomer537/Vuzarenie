"""Логика теста без HTTP: подсчёт баллов, топ типов, подходящие области.

Здесь нет request и шаблонов, поэтому эти функции легко проверять тестами.
"""
from collections import defaultdict

from django.db.models import Count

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


def areas_for(scores):
    """Подходящие области по результату теста — те же, что тест отмечает в «Моих интересах».

    Список берётся из apps.recs.interests.quiz_areas, чтобы результат и интересы не расходились.
    """
    from apps.recs.interests import quiz_areas  # здесь, чтобы не было циклического импорта

    areas = quiz_areas(scores)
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
    """Всё для показа результата: все типы, топ-2 и подходящие области (по сильным типам)."""
    types = ranked_types(scores)
    return {
        "types": types,
        "top": types[:2],
        "areas": areas_for(scores),
    }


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
