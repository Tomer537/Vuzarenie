"""Встроенный блок баллов ЕГЭ: {% load exams_tags %}{% exams_inline %} — один на сайт (components/_exams_inline.html).

Блок стоит на месте там, где нужны баллы. Логика одна (форма ExamsForm, exams-autosave.js, эндпоинт exams с JSON-ответом
на fetch, без JS — обычная отправка и возврат по next), вид — два варианта под страницу:
  variant="para" (по умолчанию) — абзац через запятую, как абзацы областей и города: подбор, страница вуза, гайд;
  variant="grid" — сетка крупных чисел, как «Мой список»: профиль, настройки, страница /exams/.
"""
from django import template

from apps.podbor import services
from apps.podbor.forms import ExamsForm

register = template.Library()


@register.inclusion_tag("components/_exams_inline.html", takes_context=True)
def exams_inline(context, form=None, next_url="", done_label="", variant="para"):
    """form — уже проверенная форма с ошибками (страница /exams/ после отправки без JS), иначе — из сохранённых баллов.
    next_url — куда вернуться без JS (по умолчанию текущий адрес). done_label — подпись кнопки, которая видна и с JS
    (на /exams/ — «Готово»); без неё кнопка «Сохранить баллы» нужна только без JS."""
    request = context["request"]
    if form is None:
        form = ExamsForm(initial=ExamsForm.initial_from(services.get_exams(request)))
    fields = form.subject_fields()
    filled = [f for f in fields if f.value() not in (None, "")]
    has_exams = bool(filled)
    bonus = form["bonus"]
    bonus_set = str(bonus.value() or "").strip() not in ("", "0")
    # Порядок: заполненные предметы, пустые (с баллами — за «ещё предметы», is-extra), «Достижения» — всегда последними;
    # в строке они только если > 0, иначе — последним пунктом раскрытия. Без баллов раскрыто всё
    items = [{"field": f, "extra": False} for f in filled]
    items += [{"field": f, "extra": has_exams} for f in fields if f not in filled]
    items.append({"field": bonus, "extra": has_exams and not bonus_set, "bonus": True,
                  "value": bonus.value() if bonus_set else ""})  # 0 — пусто: «—», как у несданного предмета
    return {
        "form": form,
        "items": items,
        "has_exams": has_exams,
        "bonus_hidden": has_exams and not bonus_set,
        "variant": "grid" if variant == "grid" else "para",
        "next": next_url or request.get_full_path(),
        "done_label": done_label,
        "csrf_token": context.get("csrf_token"),
        "user": request.user,
    }
