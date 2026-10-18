from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_POST

from . import services
from .models import InterestArea, InterestType


def see_other(name):
    """Redirect 303: после POST браузер открывает адрес обычным GET."""
    response = redirect(name)
    response.status_code = 303
    return response


def wants_json(request):
    """Запрос из quiz.js: ждёт JSON с новым блоком вопроса или адресом перехода."""
    return "application/json" in request.headers.get("Accept", "")


def quiz(request):
    """Тест (план адаптивного теста, 10.2): незаконченное прохождение — текущий вопрос;
    есть результат и нет ?again=1 — страница результата; иначе — новое прохождение."""
    run = services.get_run(request)
    if run is None:
        if "again" not in request.GET and services.has_result(request):
            return redirect("quiz_result")
        run = services.start_run(request)
    _, question = services.current_question(request, run)
    if question is None:
        return redirect("quiz_result")
    return render(request, "quiz/quiz.html", {"question": question})


@require_POST
def answer(request):
    """Ответ: кнопка choice (a / b / none) и step. Без JS — 303 на /test/ или результат, с JS — JSON."""
    if services.get_run(request) is None:
        target = "quiz_result" if services.has_result(request) else "quiz"
        if wants_json(request):
            return JsonResponse({"redirect": reverse(target)})
        return see_other(target)
    snapshot, question = services.submit_answer(request, request.POST.get("choice"), request.POST.get("step"))
    if wants_json(request):
        if question is None:
            # lead_type — луч типа-лидера мини-вспышки загорается полностью (план дизайна теста v2, 8.2); сильных типов нет — ""
            top_types = snapshot.result.top_types if snapshot.result else []
            return JsonResponse({"redirect": reverse("quiz_result"), "lead_type": top_types[0] if top_types else ""})
        return JsonResponse({"html": render_to_string("quiz/_question.html", {"question": question}, request)})
    return see_other("quiz" if question else "quiz_result")


@require_POST
def restart(request):
    """«Начать сначала» посреди теста: новое прохождение с новым seed."""
    services.start_run(request)
    return see_other("quiz")


def result(request):
    result = services.current_result(request)
    if result is None:
        if services.has_old_result(request):  # только результат старого теста (план, 7.3)
            return render(request, "quiz/result.html", {"outdated": True})
        return redirect("quiz")  # теста ещё не было

    from apps.recs.store import get_store  # здесь, чтобы не было циклического импорта

    store = get_store(request)  # «Мои области» сейчас — для текста при unclear
    interests_on = [code for code, r in store.get_all().items() if r["state"] == "on"]
    context = services.result_context(result, interests_on, store.get_prefs()["all_areas"])
    context["taken"] = services.result_date(request, result)  # подпись «[ Результат теста · 18 октября ]»
    return render(request, "quiz/result.html", context)


def dev_flash(request):
    """Проверочная страница основы редизайна (только при DEBUG, см. config/urls.py): вспышка, заливка слова,
    проявление абзаца, кнопки и строки — в обеих темах (docs/redesign-v5/PROMPT.md, этап 1).

    В шаблон templates/dev/flash.html приходят areas — [{code, name, type_code}, …] (все 16 областей)
    и types — [InterestType] по порядку R-I-A-S-E-C.
    """
    areas = [
        {"code": a.code, "name": a.name, "type_code": a.type_code}
        for a in InterestArea.objects.select_related("main_type").order_by("pk")
    ]
    themes = [("light", "Светлая"), ("dark", "Тёмная")]
    return render(request, "dev/flash.html", {"areas": areas, "types": InterestType.objects.all(), "themes": themes})
