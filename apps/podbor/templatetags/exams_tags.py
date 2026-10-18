"""Встроенный блок баллов ЕГЭ: {% load exams_tags %}{% exams_inline %} — один на сайт (components/_exams_inline.html).

Блок стоит на месте там, где нужны баллы: панель «Баллы ЕГЭ» в подборе, страница вуза, профиль, настройки и сама
страница /exams/ (для работы без JS и прямых ссылок). Форма уходит на эндпоинт exams: с JS — fetch с JSON-ответом
(exams-autosave.js), без JS — обычной отправкой и возвратом по next.
"""
from django import template

from apps.podbor import services
from apps.podbor.forms import ExamsForm

register = template.Library()


@register.inclusion_tag("components/_exams_inline.html", takes_context=True)
def exams_inline(context, form=None, next_url="", done_label=""):
    """form — уже проверенная форма с ошибками (страница /exams/ после отправки без JS), иначе — из сохранённых баллов.
    next_url — куда вернуться без JS (по умолчанию текущий адрес). done_label — подпись кнопки, которая видна и с JS
    (на /exams/ — «Готово»); без неё кнопка «Сохранить баллы» нужна только без JS."""
    request = context["request"]
    if form is None:
        form = ExamsForm(initial=ExamsForm.initial_from(services.get_exams(request)))
    fields = form.subject_fields()
    filled = [f for f in fields if f.value() not in (None, "")]
    filled_names = {f.name for f in filled}
    # С баллами в строке только заполненные предметы, остальные — за «+ предмет»; без баллов раскрыто всё
    has_exams = bool(filled)
    return {
        "form": form,
        "main": filled if has_exams else fields,
        "extra": [f for f in fields if f.name not in filled_names] if has_exams else [],
        "next": next_url or request.get_full_path(),
        "done_label": done_label,
        "csrf_token": context.get("csrf_token"),
        "user": request.user,
    }
