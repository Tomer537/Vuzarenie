"""Фильтры подписей (apps/catalog/labels.py): {% load labels_tags %}."""
from django import template

from apps.catalog import labels

register = template.Library()


@register.filter
def area_short(code, name=""):
    """Короткое имя области: {{ item.area.code|area_short:item.area.name }} → «Биология»."""
    return labels.area_short(code, name)
