from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.podbor import services as podbor_services
from apps.podbor.forms import PodborForm
from apps.quiz import services as quiz_services

from .interests import reset_to_quiz, save_selected
from .store import get_store

SHOW_ALL_PARAM = "all"  # /podbor/?all=1 — ссылка «все области» на один раз, интересы не меняются


def _podbor_url(data):
    """Адрес подбора с теми же фильтрами в GET: ссылкой можно поделиться, она ничего не сохраняет."""
    params = data.copy()
    params.pop("csrfmiddlewaretoken", None)
    for key in list(params):
        values = [v for v in params.getlist(key) if v != ""]
        if values:
            params.setlist(key, values)
        else:
            del params[key]
    query = params.urlencode()
    return f"{reverse('podbor')}?{query}" if query else reverse("podbor")


@require_POST
def interests_save(request):
    """Форма фильтров подбора и выбор областей на главной: сохраняет «Мои области» и предпочтения, потом открывает подбор.

    Пишем только здесь, по POST: открытая чужая ссылка на подбор ничего не меняет (план, 3.4).
    Ни одного отмеченного чипа — «показать все области»: интересы снимаются без исключения
    (save_selected), и подбор, лента, главная дальше работают без них.
    Если в форме ошибка (например, цена −5), ничего не сохраняем — подбор покажет ошибку сам.
    Предпочтения — только из полей, что пришли: главная шлёт одни области, город, места и цену она не трогает.
    """
    area_options = podbor_services.area_options()
    form = PodborForm(request.POST, area_options=area_options)
    if form.is_valid():
        filters = form.filters()
        store = get_store(request)
        save_selected(store, filters["area_codes"], [a["code"] for a in area_options])
        prefs = {name: filters[name] for name in ("city", "place", "max_fee") if name in request.POST}
        if prefs:
            current = store.get_prefs()
            store.set_prefs(**{**{name: current[name] for name in ("city", "place", "max_fee")}, **prefs})
    return redirect(_podbor_url(request.POST))


@require_POST
def interests_reset(request):
    """«Сбросить фильтры»: интересы снова как по тесту, город, места и цена — по умолчанию."""
    reset_to_quiz(get_store(request), quiz_services.current_result(request))
    return redirect("podbor")
