from urllib.parse import urlsplit

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts.views import _safe_next
from apps.catalog.models import Program
from apps.quiz import services as quiz_services
from apps.recs.interests import differs_from_quiz
from apps.recs.profile import get_profile
from apps.recs.store import get_store
from apps.recs.views import SHOW_ALL_PARAM

from . import services
from .forms import ExamsForm, PodborForm
from .models import SavedProgram


def _saved_ids(request):
    """id программ из «Моего списка» (для гостя пусто)."""
    if request.user.is_authenticated:
        return set(request.user.saved_programs.values_list("program_id", flat=True))
    return set()


def _exams_return_url(request):
    """Куда вернуть после ввода баллов: ?next=, иначе страница, с которой пришли (Referer), иначе подбор.

    Referer берём, только если он на нашем сайте и это не сама страница баллов.
    """
    explicit = request.POST.get("next") or request.GET.get("next")
    if explicit:
        return _safe_next(request, reverse("podbor"))
    referer = request.headers.get("Referer", "")
    if referer:
        parts = urlsplit(referer)
        if parts.netloc == request.get_host() and parts.path != reverse("exams"):
            target = parts.path + (f"?{parts.query}" if parts.query else "")
            if url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()}):
                return target
    return reverse("podbor")


def exams(request):
    """Ввод баллов ЕГЭ. Для гостя — в сессию, для вошедшего — в профиль.

    Страница сохраняет сама (exams-autosave.js): запрос с X-Requested-With: fetch получает JSON
    {"ok": true} или {"ok": false, "errors": {поле: [текст]}, "message": текст} и не уводит со страницы.
    """
    current = services.get_exams(request)
    if request.method == "POST":
        form = ExamsForm(request.POST)
        fetched = request.headers.get("X-Requested-With") == "fetch"
        if form.is_valid():
            data = form.exams()
            services.save_exams(request, data["scores"], data["bonus"])
            if fetched:
                return JsonResponse({"ok": True})
            return redirect(_exams_return_url(request))
        if fetched:
            return JsonResponse({
                "ok": False,
                "errors": {name: [str(e) for e in errors] for name, errors in form.errors.items() if name != "__all__"},
                "message": next((str(e) for e in form.non_field_errors()), "Проверьте выделенные поля."),
            })
    else:
        form = ExamsForm(initial=ExamsForm.initial_from(current))
    back_url = _exams_return_url(request)
    return render(request, "podbor/exams.html", {
        "form": form,
        # «next» уходит в форму: Referer при отправке будет уже страница баллов, поэтому фиксируем адрес сейчас
        "next": back_url,
        "back_url": back_url,
        "has_exams": bool(current["scores"]),
    })


def podbor(request):
    """Подбор программ: группы «надёжно / реально / мечта» с причинами."""
    profile = get_profile(request)  # «Мои области», предпочтения, баллы, список, лайки
    exams = profile.exams
    quiz_result = quiz_services.current_result(request)

    area_options = services.area_options()  # один подсчёт и для формы, и для цветных чипов
    # «Мои области» и предпочтения. Здесь только читаем: пишет их POST interests_save (план, 3.4).
    # Отмечаем только чипы, которые есть на странице: область без программ оставила бы ноль программ.
    saved_areas = [a["code"] for a in area_options if a["code"] in profile.interests_on]
    prefs = profile.prefs

    if request.GET:
        # Ссылка с фильтрами: areas из адреса — временная замена, без areas — мои интересы
        # all=1 — все области на один раз (форму отправили без единого чипа)
        data = request.GET.copy()
        if SHOW_ALL_PARAM in data:
            data.setlist("areas", [])
        elif "areas" not in data:
            data.setlist("areas", saved_areas)
        form = PodborForm(data, area_options=area_options)
    else:
        # Обычный заход: отмечены «Мои области», фильтры как в прошлый раз
        form = PodborForm(initial={"areas": saved_areas, **prefs}, area_options=area_options)
        if prefs["city"] not in dict(form.fields["city"].choices):
            form.initial["city"] = ""  # вуза в этом городе больше нет

    if form.is_bound and form.is_valid():
        filters = form.filters()
    else:
        initial = form.initial
        filters = {
            "area_codes": initial.get("areas", []),
            "city": initial.get("city", ""),
            "uni_slugs": [],
            "place": initial.get("place", "any"),
            "max_fee": initial.get("max_fee"),
            "only_areas": True,  # отмеченные области всегда сужают список (план, раздел 2)
        }

    result = services.podbor(profile, **filters)
    return render(request, "podbor/podbor.html", {
        "form": form,
        # Чипы областей: [{"code", "name", "type_code", "programs_count"}, …]; отмечен ли — code in selected_areas
        "area_choices": area_options,
        "selected_areas": filters["area_codes"],
        "uni_options": services.university_options(),
        "selected_unis": filters["uni_slugs"],
        "exams": services.exams_list(exams),
        "exams_total": sum(exams["scores"].values()),
        "bonus": exams["bonus"],
        "has_exams": result["has_exams"],
        "has_quiz": quiz_result is not None,
        "result": result,
        "saved_ids": _saved_ids(request),
        "figure_areas": filters["area_codes"][:3],
        # Кнопка «Сбросить фильтры» (POST interests_reset): есть что вернуть к тесту
        "can_reset": bool(request.GET) or differs_from_quiz(get_store(request), quiz_result),
    })


@login_required
@require_POST
def toggle_saved(request, pk):
    """Добавить программу в «Мой список» или убрать из него."""
    program = get_object_or_404(Program, pk=pk)
    saved, created = SavedProgram.objects.get_or_create(user=request.user, program=program)
    if not created:
        saved.delete()
    if request.headers.get("X-Requested-With") == "fetch":  # like.js: без перезагрузки страницы
        return JsonResponse({"liked": created})
    return redirect(_safe_next(request, reverse("podbor")))
