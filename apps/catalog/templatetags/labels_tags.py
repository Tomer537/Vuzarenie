"""Фильтры подписей (apps/catalog/labels.py): {% load labels_tags %}."""
from django import template

from apps.catalog import labels

register = template.Library()


@register.filter
def area_short(code, name=""):
    """Короткое имя области: {{ item.area.code|area_short:item.area.name }} → «Биология»."""
    return labels.area_short(code, name)


@register.filter
def widest_em(title):
    """Ширина самого длинного неразрывного куска имени вуза в em: style="--word: {{ title|widest_em }}" (labels.widest_em)."""
    return labels.widest_em(title)


@register.filter(is_safe=True)
def initials(name):
    """Имя вуза с неразрывными пробелами в инициалах: {{ university.name|initials }} (labels.glue_initials)."""
    return labels.glue_initials(name)
