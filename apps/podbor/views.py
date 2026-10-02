from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.accounts.views import _safe_next
from apps.catalog.models import Program
from apps.quiz import services as quiz_services

from . import services
from .forms import ExamsForm, PodborForm
from .models import SavedProgram


def _saved_ids(request):
    """id программ из «Моего списка» (для гостя пусто)."""
    if request.user.is_authenticated:
        return set(request.user.saved_programs.values_list("program_id", flat=True))
    return set()


def exams(request):
    """Ввод баллов ЕГЭ. Для гостя — в сессию, для вошедшего — в профиль."""
    current = services.get_exams(request)
    if request.method == "POST":
        form = ExamsForm(request.POST)
        if form.is_valid():
            data = form.exams()
            services.save_exams(request, data["scores"], data["bonus"], data["is_estimate"])
            return redirect(_safe_next(request, reverse("podbor")))
    else:
        form = ExamsForm(initial=ExamsForm.initial_from(current))
    return render(request, "podbor/exams.html", {
        "form": form,
        "next": request.GET.get("next", ""),
        "has_exams": bool(current["scores"]),
    })


def podbor(request):
    """Подбор программ: группы «надёжно / реально / мечта» с причинами."""
    exams = services.get_exams(request)
    quiz_scores = quiz_services.get_scores(request)

    area_options = services.area_options()  # один подсчёт и для формы, и для цветных чипов
    if request.GET:
        form = PodborForm(request.GET, area_options=area_options)
    else:
        # Первый заход: области из теста уже отмечены
        form = PodborForm(
            initial={"areas": services.default_area_codes(quiz_scores), "place": "any"},
            area_options=area_options,
        )

    if form.is_bound and form.is_valid():
        filters = form.filters()
    else:
        filters = {"area_codes": form.initial.get("areas", []), "place": "any", "only_areas": True}

    result = services.podbor(exams, **filters)
    return render(request, "podbor/podbor.html", {
        "form": form,
        # Чипы областей: [{"code", "name", "type_code", "programs_count"}, …]; отмечен ли — code in selected_areas
        "area_choices": area_options,
        "selected_areas": filters["area_codes"],
        "exams": services.exams_list(exams),
        "exams_total": sum(exams["scores"].values()),
        "bonus": exams["bonus"],
        "is_estimate": exams["is_estimate"],
        "has_exams": result["has_exams"],
        "has_quiz": bool(quiz_scores),
        "result": result,
        "saved_ids": _saved_ids(request),
        "figure_areas": filters["area_codes"][:3],
    })


@login_required
@require_POST
def toggle_saved(request, pk):
    """Добавить программу в «Мой список» или убрать из него."""
    program = get_object_or_404(Program, pk=pk)
    saved, created = SavedProgram.objects.get_or_create(user=request.user, program=program)
    if not created:
        saved.delete()
    return redirect(_safe_next(request, reverse("podbor")))
