"""Тест на сайте: сессия прохождения, ответы, сохранение результата; страница результата; области вузов.

Логика выбора пар и счёта — в engine.py (без Django). Здесь — то, что связывает её с сессией и базой
(план адаптивного теста, 5.1, 10). Функции областей вузов ниже к тесту не относятся.
"""
import secrets
import time
from collections import defaultdict

from django.db.models import Count

from apps.catalog.models import Direction, Program

from . import engine
from .bank import load_bank
from .models import InterestArea, InterestType, QuizItem, QuizResult

# Варианты ответа: (баллы, подпись). Порядок = порядок кнопок на странице.
CHOICES = [(2, "Нравится"), (1, "Всё равно"), (0, "Не нравится")]
MAX_POINTS = max(points for points, _ in CHOICES)

SESSION_KEY = "quiz_scores"  # старый тест (версия 1): проценты гостя; новый код его не читает

RUN_KEY = "quiz_run"        # незаконченное прохождение (план, 5.1)
RESULT_KEY = "quiz_result"  # результат гостя: те же поля, что у QuizResult
RESULT_FIELDS = (
    "version", "scores", "area_scores", "top_types", "top_areas", "consistency",
    "confidence", "reason", "questions_count", "seed", "answers",
)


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


# ---------- Прохождение (план адаптивного теста, 5.1, 10.2) ----------

def get_run(request):
    """Незаконченное прохождение из сессии или None."""
    run = request.session.get(RUN_KEY)
    return run if run and run.get("v") == 2 else None


def start_run(request):
    """Новое прохождение с новым seed. Старое незаконченное пропадает."""
    run = {"v": 2, "seed": secrets.randbelow(2**31), "answers": [], "shown_at": None, "progress_max": 0.0}
    request.session[RUN_KEY] = run
    return run


def question_context(request, run, snapshot):
    """Всё для блока вопроса quiz/_question.html. Запоминает, когда вопрос показан, и прогресс."""
    pair = snapshot.pending
    texts = QuizItem.objects.in_bulk([pair.a, pair.b])
    answered = len(run["answers"])
    run["progress_max"] = max(run["progress_max"], engine.progress(answered, snapshot.remaining))
    run["shown_at"] = time.time()
    request.session[RUN_KEY] = run
    return {
        "pair": pair,
        "prompt": pair.prompt,
        "item_a": texts[pair.a].text,
        "item_b": texts[pair.b].text,
        "step": snapshot.step,
        "number": answered + 1,
        "remaining": snapshot.remaining,
        "progress": round(run["progress_max"] * 100),
    }


def current_question(request, run, bank=None):
    """(Snapshot, контекст вопроса). Прохождение уже закончено (например, банк поменялся) — сохраняет
    результат и возвращает (Snapshot, None)."""
    bank = bank or load_bank()
    snapshot = engine.replay(bank, run["seed"], run["answers"])
    if snapshot.pending is None:
        finish(request, run, snapshot)
        return snapshot, None
    return snapshot, question_context(request, run, snapshot)


def submit_answer(request, choice, step):
    """Записывает ответ на текущий вопрос. Возвращает (Snapshot, контекст следующего вопроса или None).

    Ответ принимается, только если step совпадает с числом ответов: двойной клик и старая вкладка
    молча показывают текущий вопрос. Время ответа меряет сервер — от показа вопроса (shown_at).
    """
    run = get_run(request)
    bank = load_bank()
    snapshot = engine.replay(bank, run["seed"], run["answers"])
    pair = snapshot.pending
    if pair and choice in (engine.A, engine.B, engine.NONE) and str(step) == str(len(run["answers"])):
        shown_at = run.get("shown_at")
        run["answers"].append({
            "a": pair.a, "b": pair.b, "choice": choice, "kind": pair.kind,
            "ms": round((time.time() - shown_at) * 1000) if shown_at else None,
        })
        run["shown_at"] = None
        request.session[RUN_KEY] = run
    return current_question(request, run, bank)


def finish(request, run, snapshot):
    """Тест закончен: результат — в базу (вошёл) или в сессию (гость), интересы — по тесту."""
    from apps.recs.interests import take_quiz  # здесь, чтобы не было циклического импорта
    from apps.recs.store import get_store

    r = snapshot.result
    data = {
        "version": 2, "scores": r.type_scores, "area_scores": r.area_scores,
        "top_types": r.top_types, "top_areas": r.top_areas, "consistency": r.consistency,
        "confidence": r.confidence, "reason": r.reason, "questions_count": r.questions_count,
        "seed": run["seed"], "answers": run["answers"],
    }
    if request.user.is_authenticated:
        result = QuizResult.objects.create(user=request.user, **data)
    else:
        request.session[RESULT_KEY] = data
        result = QuizResult(**data)
    request.session.pop(RUN_KEY, None)
    take_quiz(get_store(request), r.type_scores)  # области сильных типов — в «Мои интересы»
    return result


# ---------- Текущий результат ----------

def latest_result(user):
    """Последний результат нового теста (версия 2) или None. Старые результаты не читаются (7.3)."""
    return user.quiz_results.filter(version=2).first()  # ordering = -created_at


def current_result(request):
    """Результат текущего человека: у пользователя — из базы, у гостя — из сессии (несохранённый
    QuizResult с теми же полями). Нет результата версии 2 — None."""
    if request.user.is_authenticated:
        latest = latest_result(request.user)
        if latest:
            return latest
    data = request.session.get(RESULT_KEY)
    if data and data.get("version") == 2:
        return QuizResult(**{k: data[k] for k in RESULT_FIELDS if k in data})
    return None


def get_scores(request):
    """Проценты типов последнего результата или None."""
    result = current_result(request)
    return result.scores if result else None


def has_result(request):
    """Есть ли уже результат нового теста (у пользователя в базе или у гостя в сессии)."""
    return current_result(request) is not None


def result_context(scores):
    """Всё для показа результата: все типы, ведущие (сильные) типы и подходящие области.

    top — сильные типы (1–3), те же, по которым тест отмечает чипы (apps.recs.interests.strong_types).
    Пусто, если тест ничего не различает (больше трёх сильных): тогда страница честно пишет
    «Явного типа нет», а чипы не отмечаются.
    """
    from apps.recs.interests import strong_types  # здесь, чтобы не было циклического импорта

    types = ranked_types(scores)
    strong = strong_types(scores)
    top = [t for t in types if t.code in strong]
    return {
        "types": types,
        "top": top,
        "top_codes": [t.code for t in top],
        "areas": areas_for(scores),
    }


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


def attach_areas(universities, n=3, areas=None):
    """Каждому вузу из списка добавляет .areas — метки для карточки. Один запрос на всех.

    areas — уже загруженные all_areas() (например, profile.all_areas), чтобы не читать их ещё раз.
    """
    areas = areas if areas is not None else all_areas()
    codes = defaultdict(list)
    for uni_id, code in Program.objects.filter(
        university_id__in=[u.id for u in universities]
    ).values_list("university_id", "direction__code"):
        codes[uni_id].append(code)
    for u in universities:
        u.areas = top_areas(codes[u.id], areas, n)
    return universities


def result_area_codes(scores):
    """Коды областей для фигур на страницах после теста (результат, лента, профиль).

    Области сильных типов — тех же, что отмечает тест; сильных нет — пусто (смесь фигур).
    """
    from apps.recs.interests import strong_types  # здесь, чтобы не было циклического импорта

    top = strong_types(scores)
    # Только области, чей главный тип — сильный (фигуры того же цвета, что и тип)
    rows = InterestArea.objects.filter(main_type__code__in=top).values_list("code", "main_type__code")
    # Сначала области более сильного типа; внутри типа — порядок в базе
    rows = sorted(rows.order_by("pk"), key=lambda row: top.index(row[1]))
    return [code for code, _ in rows]
