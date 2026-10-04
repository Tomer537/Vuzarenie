"""Временная проверочная страница состояний теста (только при DEBUG). Удалить перед PR.

/dev/quiz/ — список состояний, /dev/quiz/?state=clear-1 — страница результата в этом состоянии.
Результат собирается так же, как его показывает views.result, но без прохождения.
"""
from django.shortcuts import render

from . import services
from .models import QuizResult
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


def dev_quiz_states(request):
    state = request.GET.get("state")
    if state == "outdated":
        return render(request, "quiz/result.html", {"outdated": True})
    if state in RESULT_STATES:
        top_types, top_areas, confidence, reason = RESULT_STATES[state]
        result = QuizResult(**quiz_result_data(top_types, top_areas, confidence, reason=reason))
        context = services.result_context(result)
        context["figure_areas"] = services.result_area_codes(result)
        return render(request, "quiz/result.html", context)
    return render(request, "dev/quiz_states.html", {"results": [*RESULT_STATES, "outdated"]})
