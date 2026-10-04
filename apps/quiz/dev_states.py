"""Временная проверочная страница состояний теста (только при DEBUG). Удалить перед PR.

/dev/quiz/ — список состояний, /dev/quiz/?state=clear-1 — страница в этом состоянии.
Результат собирается так же, как его показывает views.result, но без прохождения.
Вопрос — той же services.question_context, что и у view, на настоящих занятиях банка.
Клик по ответу уводит на настоящий /test/.
"""
from types import SimpleNamespace

from django.shortcuts import render

from . import config, engine, services
from .models import QuizItem, QuizResult
from .testing import quiz_result_data

# состояние: (сильные типы, подходящие области, уверенность, причина)
RESULT_STATES = {
    "clear-1":              (["artistic"], ["design", "media", "philology"], "clear", ""),
    "clear-2":              (["realistic", "investigative"], ["engineering", "it", "physics", "biology"], "clear", ""),
    "mixed-3":              (["artistic", "social", "realistic"], ["design", "psychology", "engineering", "media"], "mixed", ""),
    "mixed-1":              (["investigative"], ["physics", "chemistry", "biology"], "mixed", ""),
    "mixed-2":              (["enterprising", "conventional"], ["management", "economics", "law", "math"], "mixed", ""),
    "unclear-flat":         ([], [], "unclear", "flat"),
    "unclear-undecided":    ([], [], "unclear", "undecided"),
    "unclear-inconsistent": ([], [], "unclear", "inconsistent"),
    "unclear-too-fast":     ([], [], "unclear", "too_fast"),
}


# состояние: номер вопроса, сколько примерно осталось (прогресс = ответов / (ответов + осталось))
QUESTION_STATES = {
    "q-first":     (1, 24),   # «Около 5 минут», прогресс 0
    "q-middle":    (12, 11),  # прогресс 50
    "q-long":      (3, 21),   # самое длинное занятие (70 знаков) против 67-знакового
    "q-short":     (4, 20),   # два коротких
    "q-last":      (24, 1),   # «Ещё пара вопросов», прогресс 96
    "q-same-type": (6, 18),   # оба занятия одного типа
}


def question_pair(state):
    """Два настоящих занятия банка для состояния вопроса."""
    items = sorted(QuizItem.objects.filter(is_active=True), key=lambda i: (len(i.text), i.pk))
    if state == "q-long":
        longest = items[-1]
        return longest, next(i for i in reversed(items) if len(i.text) == 67)
    if state == "q-short":
        return items[0], items[1]
    if state == "q-same-type":
        general = QuizItem.objects.filter(interest_type__code="artistic").first()
        return general, QuizItem.objects.filter(area__main_type__code="artistic").first()
    n = QUESTION_STATES[state][0]
    return items[(n * 37) % len(items)], items[(n * 37 + 71) % len(items)]


def question_state(state):
    number, remaining = QUESTION_STATES[state]
    a, b = question_pair(state)
    prompt = config.PROMPTS[(number - 1) % len(config.PROMPTS)]  # как в engine: по номеру шага
    run = {"answers": [None] * (number - 1), "progress_max": 0.0}
    snapshot = SimpleNamespace(pending=engine.Pair(a.pk, b.pk, engine.PAIR, prompt), step=number - 1, remaining=remaining)
    # question_context пишет в сессию — подсовываем пустую, чтобы не задеть настоящее прохождение
    return services.question_context(SimpleNamespace(session={}), run, snapshot)


def dev_quiz_states(request):
    state = request.GET.get("state")
    if state in QUESTION_STATES:
        return render(request, "quiz/quiz.html", {"question": question_state(state)})
    if state == "outdated":
        return render(request, "quiz/result.html", {"outdated": True})
    if state in RESULT_STATES:
        top_types, top_areas, confidence, reason = RESULT_STATES[state]
        result = QuizResult(**quiz_result_data(top_types, top_areas, confidence, reason=reason))
        context = services.result_context(result)
        context["figure_areas"] = services.result_area_codes(result)
        return render(request, "quiz/result.html", context)
    return render(request, "dev/quiz_states.html", {"questions": QUESTION_STATES, "results": [*RESULT_STATES, "outdated"]})
