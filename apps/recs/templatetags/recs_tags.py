"""Фильтры для шаблонов рекомендаций: {% load recs_tags %}."""
from django import template

from apps.podbor.services import plural as plural_word

register = template.Library()


@register.filter
def type_class(type_code):
    """Класс цвета типа области — один на весь сайт: точки, чипы, графики. {{ item.type_code|type_class }} →
    « c--<тип>»; типа нет — пусто (нейтрально, без цвета). «Выбранность» области («Мои области», marked)
    цвет не меняет: её показывает подложка с рамкой .is-chosen (--pick-*)."""
    return f" c--{type_code}" if type_code else ""


@register.filter
def plural(number, forms):
    """Слово для числа: {{ n }} {{ n|plural:"программа,программы,программ" }} → «2 программы»."""
    one, few, many = forms.split(",")
    return plural_word(int(number), one, few, many)
