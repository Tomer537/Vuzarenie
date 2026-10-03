"""Данные для главной админки: цифры и список «что заполнить».

В шаблоне: {% load admin_dashboard %}{% admin_dashboard as dash %}
dash.stats — плитки с цифрами, dash.todo — что не заполнено (со ссылкой на отфильтрованный список).
"""
from django import template
from django.urls import reverse

from apps.accounts.models import User
from apps.catalog.models import Program, University
from apps.news.models import NewsItem, NewsSource
from apps.scores.models import PassingScore

register = template.Library()


def _link(name, query=""):
    return reverse(f"admin:{name}_changelist") + (f"?{query}" if query else "")


@register.simple_tag
def admin_dashboard():
    programs = Program.objects.all()
    stats = [
        {"label": "Вузов", "value": University.objects.count(), "url": _link("catalog_university")},
        {"label": "Программ", "value": programs.count(), "url": _link("catalog_program")},
        {"label": "Проходных баллов", "value": PassingScore.objects.count(), "url": _link("scores_passingscore")},
        {"label": "Пользователей", "value": User.objects.count(), "url": _link("accounts_user")},
    ]
    todo = [
        {
            "label": "Вузы без программ",
            "value": University.objects.filter(programs__isnull=True).count(),
            "url": _link("catalog_university", "has_programs=no"),
        },
        {
            "label": "Программы без предметов ЕГЭ",
            "hint": "без них подбор не посчитает шансы",
            "value": programs.filter(subjects__isnull=True).count(),
            "url": _link("catalog_program", "has_subjects=no"),
        },
        {
            "label": "Программы без проходных баллов",
            "hint": "нужны хотя бы за 2 года",
            "value": programs.filter(scores__isnull=True).count(),
            "url": _link("catalog_program", "has_scores=no"),
        },
        {
            "label": "Программы без стоимости",
            "value": programs.filter(tuition_fee__isnull=True).count(),
            "url": _link("catalog_program", "has_fee=no"),
        },
        {
            "label": "Новости ждут проверки",
            "value": NewsItem.objects.filter(status=NewsItem.Status.PENDING).count(),
            "url": _link("news_newsitem", "status__exact=pending"),
        },
        {
            "label": "Источники новостей с ошибкой",
            "value": NewsSource.objects.exclude(last_error="").count(),
            "url": _link("news_newssource", "has_error=yes"),
        },
    ]
    return {"stats": stats, "todo": todo, "todo_left": sum(1 for t in todo if t["value"])}
