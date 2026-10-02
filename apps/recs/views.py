from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.podbor import services as podbor_services
from apps.podbor.forms import PodborForm
from apps.quiz import services as quiz_services

from .interests import reset_to_quiz, save_selected
from .store import get_store

SHOW_ALL_PARAM = "all"  # /podbor/?all=1 — все области на один раз, интересы не меняются


def _podbor_url(data, show_all=False):
    """Адрес подбора с теми же фильтрами в GET: ссылкой можно поделиться, она ничего не сохраняет."""
    params = data.copy()
    params.pop("csrfmiddlewaretoken", None)
    for key in list(params):
        values = [v for v in params.getlist(key) if v != ""]
        if values:
            params.setlist(key, values)
        else:
            del params[key]
    if show_all:
        params[SHOW_ALL_PARAM] = "1"
    query = params.urlencode()
    return f"{reverse('podbor')}?{query}" if query else reverse("podbor")


@require_POST
def interests_save(request):
    """Форма фильтров подбора: сохраняет «Мои интересы» и предпочтения, потом открывает подбор.

    Пишем только здесь, по POST: открытая чужая ссылка на подбор ничего не меняет (план, 3.4).
    Ни одного отмеченного чипа — это «показать все области», а не «исключить всё»: интересы
    не трогаем, сохраняем только предпочтения и открываем подбор с all=1.
    Если в форме ошибка (например, цена −5), ничего не сохраняем — подбор покажет ошибку сам.
    """
    area_options = podbor_services.area_options()
    form = PodborForm(request.POST, area_options=area_options)
    show_all = False
    if form.is_valid():
        filters = form.filters()
        store = get_store(request)
        if filters["area_codes"]:
            save_selected(store, filters["area_codes"], [a["code"] for a in area_options])
        else:
            show_all = True
        store.set_prefs(city=filters["city"], place=filters["place"], max_fee=filters["max_fee"])
    return redirect(_podbor_url(request.POST, show_all))


@require_POST
def interests_reset(request):
    """«Сбросить фильтры»: интересы снова как по тесту, город, места и цена — по умолчанию."""
    reset_to_quiz(get_store(request), quiz_services.get_scores(request))
    return redirect("podbor")
