from urllib.parse import urlencode, urlsplit

from django import forms
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import Resolver404, resolve, reverse
from django.views.decorators.http import require_POST

from apps.accounts.views import _safe_next, wanted_state
from apps.catalog import labels
from apps.catalog.models import Program, University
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


def _came_from(next_url):
    """Откуда пришли на /exams/ (по next): (подпись, раздел шапки, из подбора ли).
    Подпись — «Профиль» (и настройки), «Как пользоваться» (гайд — его же подпись), короткое имя вуза, иначе «Подбор».
    Раздел шапки (имя маршрута, по которому она подсвечивает раздел) — profile, podbor или university_detail («Вузы»);
    гайд и чужие адреса — "": ничего не подсвечено. Кнопка «Подобрать программы» — только когда пришли из подбора."""
    try:
        match = resolve(urlsplit(next_url).path)
    except Resolver404:
        return "Подбор", "", True
    if match.url_name in ("profile", "profile_edit"):
        return "Профиль", "profile", False
    if match.url_name == "guide":
        return "Как пользоваться", "", False
    if match.url_name == "university_detail":
        university = University.objects.filter(slug=match.kwargs["slug"]).first()
        if university:
            return university.short_name or university.name, "university_detail", False
    from_podbor = match.url_name == "podbor"
    return "Подбор", "podbor" if from_podbor else "", from_podbor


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
            return redirect(_safe_next(request, reverse("podbor")))
        if fetched:
            return JsonResponse({
                "ok": False,
                "errors": {name: [str(e) for e in errors] for name, errors in form.errors.items() if name != "__all__"},
                "message": next((str(e) for e in form.non_field_errors()), "Проверьте выделенные поля."),
            })
    else:
        form = ExamsForm(initial=ExamsForm.initial_from(current))
    back_url = _safe_next(request, reverse("podbor"))
    place, nav_section, from_podbor = _came_from(back_url)
    return render(request, "podbor/exams.html", {
        "form": form,
        "next": request.GET.get("next", ""),
        "back_url": back_url,
        "has_exams": bool(current["scores"]),
        "place": place,  # подпись [ … ]: откуда пришли
        "nav_section": nav_section,  # раздел шапки по next (components/_header.html), "" — ничего не подсвечено
        # Кнопка: «Подобрать программы» — только первый ввод из подбора; иначе «Готово» (вернуться по next)
        "done_label": "Подобрать программы" if from_podbor and not current["scores"] else "Готово",
    })


def _without_invalid(form, data, saved_areas):
    """Неверный параметр в адресе (город без программ, «abc» в цене, неизвестная область) отбрасывает только себя:
    остальные фильтры и «Мои области» остаются. У списка (areas, unis) уходят только неверные значения; не осталось
    ни одной области — «Мои области». Возвращает исправленную копию data."""
    data = data.copy()
    for name in form.errors:
        field = form.fields.get(name)
        if isinstance(field, forms.MultipleChoiceField):
            valid = {str(value) for value, _ in field.choices}
            kept = [value for value in data.getlist(name) if value in valid]
            data.setlist(name, kept if kept or name != "areas" else saved_areas)
        else:
            data.pop(name, None)
    return data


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
        # Ссылка с фильтрами: areas из адреса — временная замена, без areas — мои интересы.
        # all=1 — все области на один раз (форму отправили без единого чипа); так же only_areas без areas —
        # форма главной без отмеченных областей («Показать все программы»)
        data = request.GET.copy()
        if SHOW_ALL_PARAM in data or ("only_areas" in data and "areas" not in data):
            data.setlist("areas", [])
        elif "areas" not in data:
            data.setlist("areas", saved_areas)
        form = PodborForm(data, area_options=area_options)
        if not form.is_valid():
            form = PodborForm(_without_invalid(form, data, saved_areas), area_options=area_options)
    else:
        # Обычный заход: отмечены «Мои области», фильтры как в прошлый раз
        form = PodborForm(initial={"areas": saved_areas, **prefs}, area_options=area_options)
        if prefs["city"] not in dict(form.fields["city"].choices):
            form.initial["city"] = ""  # вуза в этом городе больше нет

    if form.is_bound and form.is_valid():
        filters = form.filters()
    else:
        # Обычный заход; адрес, который не исправить, — тоже «Мои области» и прошлые фильтры
        initial = {"areas": saved_areas, **prefs} if form.is_bound else form.initial
        filters = {
            "area_codes": initial.get("areas", []),
            "city": initial.get("city", ""),
            "uni_slugs": [],
            "place": initial.get("place", "any"),
            "max_fee": initial.get("max_fee"),
            "only_areas": True,  # отмеченные области всегда сужают список (план, раздел 2)
        }

    # Все области — тот же фильтр, что ни одной: без отбора по областям, видны и программы вне областей.
    # Отметки в панели остаются как выбрал человек (filters["area_codes"])
    search = filters
    if area_options and {a["code"] for a in area_options} <= set(filters["area_codes"]):
        search = {**filters, "area_codes": []}
    result = services.podbor(profile, **search)
    # Области абзацем, как на главной: в порядке базы (pk), а не по числу программ
    order = {area.code: i for i, area in enumerate(profile.all_areas)}
    area_choices = sorted(area_options, key=lambda a: order.get(a["code"], len(order)))
    selected = [a["code"] for a in area_choices if a["code"] in filters["area_codes"]]
    return render(request, "podbor/podbor.html", {
        "form": form,
        # Области абзацем: [{"code", "name", "type_code", "programs_count"}, …]; отмечена ли — code in selected_areas
        "area_choices": area_choices,
        "selected_areas": filters["area_codes"],
        # Фраза «Программы по [областям] в [городе] для суммы [286]» (PROMPT 6.5): тексты кнопок
        # Ни одной области и все области — один фильтр, одно название «всем областям». Две формы: на десктопе
        # словами до двух областей, на телефоне — одна (CSS показывает нужную)
        "sentence_areas": labels.areas_dative(selected, total=len(area_choices)),
        "sentence_areas_narrow": labels.areas_dative(selected, total=len(area_choices), listed=labels.AREAS_LISTED_NARROW),
        "sentence_city": labels.city_in(filters["city"]),
        "best_sum": services.best_three_sum(exams),  # None — баллов нет: «[введите баллы]»
        "uni_options": services.university_options(),
        "selected_unis": filters["uni_slugs"],
        "exams": services.exams_list(exams),
        "bonus": exams["bonus"],
        "has_exams": result["has_exams"],
        "has_quiz": quiz_result is not None,
        "result": result,
        "saved_ids": _saved_ids(request),
        # «Ещё N программ доступны только на платной основе»: ссылка — те же фильтры с «Только платное» (GET без JS)
        "paid_url": _filters_url({**filters, "place": "paid"}),
        # «N программ не подходят по предметам»: «по предметам» — к баллам, без JS — /exams/ с возвратом на эти фильтры
        "exams_url": f"{reverse('exams')}?{urlencode({'next': request.get_full_path()})}",
        # Кнопка «Сбросить фильтры» (POST interests_reset): есть что вернуть к тесту
        "can_reset": bool(request.GET) or differs_from_quiz(get_store(request), quiz_result),
    })


def _filters_url(filters):
    """Адрес подбора с этими фильтрами — временный выбор, как ссылки с результата теста и гайда (only_areas=on)."""
    params = [("areas", code) for code in filters["area_codes"]] + [("only_areas", "on")]
    params += [(key, filters[key]) for key in ("city", "place", "max_fee") if filters.get(key) not in (None, "")]
    params += [("unis", slug) for slug in filters["uni_slugs"]]
    return f"{reverse('podbor')}?{urlencode(params)}"


@login_required
@require_POST
def toggle_saved(request, pk):
    """Добавить программу в «Мой список» или убрать из него: on=1 / on=0 (wanted_state), без on — переключить."""
    program = get_object_or_404(Program, pk=pk)
    saved = SavedProgram.objects.filter(user=request.user, program=program)
    liked = wanted_state(request, saved.exists())
    if liked:
        SavedProgram.objects.get_or_create(user=request.user, program=program)
    else:
        saved.delete()
    if request.headers.get("X-Requested-With") == "fetch":  # like.js: без перезагрузки страницы
        return JsonResponse({"liked": liked})
    return redirect(_safe_next(request, reverse("podbor")))
