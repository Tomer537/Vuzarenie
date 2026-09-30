from django.shortcuts import redirect, render

from . import services
from .models import Question, QuizResult


def quiz(request):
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

    types = services.ranked_types(scores)
    top = types[:2]
    return render(request, "quiz/result.html", {
        "types": types,
        "top": top,
        "areas": services.areas_for([t.code for t in top]),
    })
