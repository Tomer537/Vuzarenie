from django.shortcuts import redirect, render

from apps.recs.interests import take_quiz
from apps.recs.store import get_store

from . import figures
from .models import InterestArea

from . import services
from .models import Question, QuizResult


def quiz(request):
    # Тест уже пройден — показываем результат; заново — только по ссылке с ?again=1
    if request.method == "GET" and "again" not in request.GET and services.has_result(request):
        return redirect("quiz_result")

    questions = list(Question.objects.filter(is_active=True).select_related("interest_type"))
    error = None

    if request.method == "POST":
        answers, missing = services.read_answers(request.POST, questions)
        if missing:
            error = f"Ответьте на все вопросы. Пропущено: {missing}."
            for q in questions:  # чтобы не терять уже выбранные ответы
                q.answer = answers.get(q.id)
        else:
            scores = services.calculate_scores(questions, answers)
            request.session[services.SESSION_KEY] = scores  # для гостя и на всякий случай
            if request.user.is_authenticated:
                QuizResult.objects.create(user=request.user, scores=scores)
            take_quiz(get_store(request), scores)  # области сильных типов — в «Мои интересы»
            return redirect("quiz_result")

    return render(request, "quiz/quiz.html", {
        "questions": questions,
        "choices": services.CHOICES,
        "error": error,
    })


def result(request):
    scores = services.get_scores(request)
    if not scores:
        return redirect("quiz")  # теста ещё не было

    context = services.result_context(scores)
    context["figure_areas"] = services.result_area_codes(scores)
    return render(request, "quiz/result.html", context)


def dev_figures(request):
    """Проверочная страница фигур (только при DEBUG, см. config/urls.py).

    В шаблон templates/dev/figures.html приходит areas: список областей,
    у каждой code, name, type_code (для класса c--<код>) и figures — [{"name", "path", "svg"}, …].
    """
    areas = [
        {"code": a.code, "name": a.name, "type_code": a.type_code, "figures": figures.area_figures(a.code)}
        for a in InterestArea.objects.select_related("main_type").order_by("pk")
    ]
    return render(request, "dev/figures.html", {"areas": areas})
