"""Фильтры для шаблонов рекомендаций: {% load recs_tags %}."""
from django import template

from apps.podbor.services import plural as plural_word

register = template.Library()


@register.filter
def plural(number, forms):
    """Слово для числа: {{ n }} {{ n|plural:"программа,программы,программ" }} → «2 программы»."""
    one, few, many = forms.split(",")
    return plural_word(int(number), one, few, many)
