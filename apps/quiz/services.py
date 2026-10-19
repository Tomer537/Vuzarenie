"""Тест на сайте: сессия прохождения, ответы, сохранение результата; страница результата; области вузов.

Логика выбора пар и счёта — в engine.py (без Django). Здесь — то, что связывает её с сессией и базой
(план адаптивного теста, 5.1, 10). Функции областей вузов ниже к тесту не относятся.
"""
import json
import secrets
import time
from datetime import datetime
from urllib.parse import urlencode

from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

from apps.catalog.labels import TYPE_PHRASES, join_ru
from apps.catalog.models import Direction

from . import config, engine
from .bank import load_bank
from .models import InterestArea, InterestType, QuizItem, QuizResult

SESSION_KEY = "quiz_scores"  # старый тест (версия 1): проценты гостя; новый код его не читает

RUN_KEY = "quiz_run"        # незаконченное прохождение (план, 5.1)
RESULT_KEY = "quiz_result"  # результат гостя: те же поля, что у QuizResult
RESULT_DATE_KEY = "quiz_result_date"  # когда гость прошёл тест (ISO): подпись результата
RESULT_FIELDS = (
    "version", "scores", "area_scores", "top_types", "top_areas", "consistency",
    "confidence", "reason", "questions_count", "seed", "answers",
)


def ranked_types(scores):
    """Все типы от большего балла к меньшему. При равенстве — по порядку в админке."""
    types = list(InterestType.objects.all())
    for t in types:
        t.score = scores.get(t.code, 0)
    return sorted(types, key=lambda t: (-t.score, t.order))


TYPE_GROUPS = (("strong", "Сильнее всего"), ("noticeable", "Тоже заметно"), ("less", "Меньше"))


def type_groups(types, top):
    """Соотношение типов словами — вместо процентов на странице результата (тест не мерит так точно).

    types — все шесть с .score (ranked_types, по убыванию), top — сильные типы результата (те же, что в заголовке).
    «Сильнее всего» — ровно top; «Тоже заметно» — остальные типы, чей счёт ближе к самому слабому из сильных, чем к самому
    слабому из всех: score > (min(top) + min(all)) / 2; «Меньше» — остальные. Счёт — те же сохранённые величины, что
    давали проценты (result.scores); расчёт теста и выбор сильных типов не меняются (engine.strong_of).
    Возвращает [{"code", "title", "types"}, …] без пустых групп; сильных нет (тип не определён) — [].
    """
    if not top:
        return []
    strong = {t.code for t in top}
    rest = [t for t in types if t.code not in strong]
    border = (min(t.score for t in top) + min(t.score for t in types)) / 2
    members = {
        "strong": list(top),
        "noticeable": [t for t in rest if t.score > border],
        "less": [t for t in rest if t.score <= border],
    }
    return [{"code": code, "title": title, "types": members[code]} for code, title in TYPE_GROUPS if members[code]]


def areas_for(result):
    """Подходящие области по результату теста — те же, что тест отмечает в «Моих областях».

    Список берётся из apps.recs.interests.quiz_areas, чтобы результат и интересы не расходились.
    """
    from apps.recs.interests import quiz_areas  # здесь, чтобы не было циклического импорта

    areas = quiz_areas(result)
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


FLASH_FULL_ANSWERS = 6  # столько ответов за тип — его луч мини-вспышки горит полностью (PROMPT 8)


def flash_levels(run, bank):
    """Доли лучей мини-вспышки теста: {тип: min(1, ответов за тип / 6)} по ответам этого прохождения.

    Ответ «за тип» — выбранное занятие этого типа; «Не могу выбрать» не считается. Все типы банка, нули тоже:
    quiz.js гасит луч, если доля стала нулевой (после «Начать заново»)."""
    counts = dict.fromkeys(bank.type_areas, 0)
    for answer in run["answers"]:
        item = bank.items.get(answer.get(answer["choice"])) if answer["choice"] in (engine.A, engine.B) else None
        if item is not None and item.type_code in counts:
            counts[item.type_code] += 1
    return {code: round(min(1, n / FLASH_FULL_ANSWERS), 3) for code, n in counts.items()}


def question_context(request, run, snapshot, bank):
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
        # Тип занятия (свой у общего, главный тип области у занятия области) — цвет заливки ответа; нет — пусто
        "item_a_type": bank.items[pair.a].type_code if pair.a in bank.items else "",
        "item_b_type": bank.items[pair.b].type_code if pair.b in bank.items else "",
        # Мини-вспышка у счётчика: JSON {тип: 0..1}, в data-levels блока вопроса
        "levels": json.dumps(flash_levels(run, bank)),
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
    return snapshot, question_context(request, run, snapshot, bank)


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
        # Дата прохождения — для подписи «[ Результат теста · 18 октября ]» (у гостя записи в базе нет)
        request.session[RESULT_DATE_KEY] = timezone.now().isoformat()
        result = QuizResult(**data)
    request.session.pop(RUN_KEY, None)
    take_quiz(get_store(request), result)  # подходящие области — в «Мои области»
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


def result_date(request, result):
    """Когда пройден тест: у вошедшего — дата записи в базе, у гостя — из сессии (RESULT_DATE_KEY). Нет — None
    (результат гостя, сохранённый до появления поля)."""
    if result.pk:
        return result.created_at
    finished = request.session.get(RESULT_DATE_KEY)
    try:
        return datetime.fromisoformat(finished) if finished else None
    except ValueError:
        return None


def has_old_result(request):
    """Есть только результат старого теста (версия 1): «Тест обновился — пройдите заново» (7.3)."""
    if request.user.is_authenticated:
        return request.user.quiz_results.filter(version=1).exists()
    return SESSION_KEY in request.session


def get_scores(request):
    """Проценты типов последнего результата или None."""
    result = current_result(request)
    return result.scores if result else None


def has_result(request):
    """Есть ли уже результат нового теста (у пользователя в базе или у гостя в сессии)."""
    return current_result(request) is not None


def likely_types(result, types):
    """«Похоже на: …» при too_fast: сильные типы по 5.3 из сохранённых процентов, если их 1–3.

    Тест обнулил top_types (ответы слишком быстрые), но проценты сохранены — считаем по ним тем же
    правилом engine.strong_of. Проценты округлены, поэтому на самой границе порога возможна разница
    в один процент с тем, что видел тест. Это только подпись: чипы и области по ней не отмечаются.
    """
    if result.confidence != engine.UNCLEAR or result.reason != "too_fast":
        return []
    order = [t.code for t in sorted(types, key=lambda t: t.order)]
    strong = engine.strong_of({t.code: t.score / 100 for t in types}, order)
    if not 1 <= len(strong) <= config.MAX_STRONG:
        return []
    by_code = {t.code: t for t in types}
    return [by_code[code] for code in strong]


def result_context(result, interests_on=(), all_areas_mode=False):
    """Всё для показа результата (план адаптивного теста, 6.1, 6.3).

    types — все шесть типов с .score (процент; на странице не показывается), по убыванию; type_groups — они же
    группами словами (type_groups); top — сильные типы (result.top_types,
    0–3, лучший первым) — те же, по которым тест отмечает чипы; areas — подходящие области
    (result.top_areas). confidence: clear / mixed / unclear, reason — причина unclear.
    При unclear top и areas пустые: страница пишет «Явного типа нет», чипы не отмечаются.
    likely — при too_fast сильные типы по процентам (1–3) для строки «Похоже на: …», иначе пусто.
    Для страницы на бумаге (PROMPT 6.4): у области .programs_count (сумма по направлениям), top_phrase —
    короткие фразы сильных типов, giant_chars — длина самого длинного названия, podbor_url — подбор с областями.
    interests_on, all_areas_mode — «Мои области» сейчас (коды on и режим «все области»): при unclear
    страница пишет, что на самом деле стоит в подборе. my_areas — эти области (InterestArea) по порядку
    в базе; в режиме «все области» пусто — интересы не учитываются.
    """
    types = ranked_types(result.scores)
    by_code = {t.code: t for t in types}
    top = [by_code[code] for code in result.top_types if code in by_code]
    areas = areas_for(result)
    for area in areas:
        # «34 программы» в строке области: у каждой программы одна область, поэтому сумма по направлениям
        area.programs_count = sum(d.programs_count for d in area.directions)
    return {
        "types": types,
        "top": top,
        "top_codes": [t.code for t in top],
        "type_groups": type_groups(types, top),  # «Сильнее всего / Тоже заметно / Меньше» вместо процентов
        "top_codes_str": " ".join(t.code for t in top),  # вспышка результата: горят сильные, сильнейший первым
        # «Вам интересно разбираться, как всё устроено, и помогать людям» (PROMPT 6.4)
        "top_phrase": join_ru([TYPE_PHRASES.get(t.code, "") for t in top]),
        # Самая длинная строка-слово огромного заголовка в буквах: шрифт уменьшается, чтобы слово не вылезало
        # за край. У трёх типов за первым именем стоит запятая — она на той же строке
        "giant_chars": max((len(t.name) + (1 if i == 0 and len(top) == 3 else 0) for i, t in enumerate(top)), default=0),
        # «Смотреть программы» — подбор с областями результата (временный фильтр)
        "podbor_url": reverse("podbor") + (
            "?" + urlencode([("areas", a.code) for a in areas] + [("only_areas", "on")]) if areas else ""
        ),
        "likely": likely_types(result, types),
        "areas": areas,
        "confidence": result.confidence,
        "reason": result.reason,
        "my_areas": [] if all_areas_mode else list(
            InterestArea.objects.filter(code__in=list(interests_on)).order_by("pk")
        ),
    }


# ---------- Области вузов и программ (цвет по типу, docs/Визуальный-план-v4.md, раздел 2) ----------

def all_areas():
    """Все области с их типом. Один запрос; дальше сопоставление идёт в Python."""
    return list(InterestArea.objects.select_related("main_type").order_by("pk"))


def area_for_direction(direction_code, areas):
    """Первая область, в которую входит направление, или None."""
    for area in areas:
        if area.matches_code(direction_code):
            return area
    return None


def top_areas(direction_codes, areas, n=2, marked=()):
    """Области вуза, у которых есть программы. direction_codes — коды направлений программ.

    Порядок: сначала marked (выбранные «Мои области», profile.interests_on), потом остальные;
    внутри каждой группы больше программ — выше, при равенстве — по названию.
    Возвращает [{"code", "name", "type_code", "programs_count", "marked"}, …], до n штук (n=None — все);
    marked — область отмечена («Мои области»): у неё отметка .is-chosen; цвет типа есть у всех.
    """
    counted = []
    for area in areas:
        count = sum(1 for code in direction_codes if area.matches_code(code))
        if count:
            counted.append((count, area))
    counted.sort(key=lambda item: (item[1].code not in marked, -item[0], item[1].name))
    return [
        {"code": a.code, "name": a.name, "type_code": a.type_code, "programs_count": c, "marked": a.code in marked}
        for c, a in counted[:n]
    ]


