"""Тег для шаблонов: {% load figures %} {% get_figures "feed" figure_areas as figures %}."""
from django import template

from apps.quiz.figures import figures_for

register = template.Library()


@register.simple_tag
def get_figures(page, area_codes=None):
    """Фигуры для страницы page. area_codes — список кодов областей (может быть пустым)."""
    return figures_for(page, area_codes or [])
