# Ссылка на Яндекс Карты → координаты точки вуза (для JS API: тёмная тема, своя метка, без рекламы).
from urllib.parse import parse_qs, urlsplit

import apps.catalog.models
from django.db import migrations, models


def url_to_point(apps, schema_editor):
    """Из старой ссылки берём pt= или ll= («долгота,широта») → «широта, долгота»."""
    University = apps.get_model("catalog", "University")
    for uni in University.objects.exclude(yandex_map_url=""):
        query = parse_qs(urlsplit(uni.yandex_map_url).query)
        value = (query.get("pt") or query.get("ll") or [""])[0]
        parts = value.split(",")[:2]
        if len(parts) == 2:
            uni.map_point = f"{parts[1]}, {parts[0]}"
            uni.save(update_fields=["map_point"])


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_university_yandex_map_url'),
    ]

    operations = [
        migrations.AddField(
            model_name='university',
            name='map_point',
            field=models.CharField(blank=True, help_text='Широта, долгота — например 55.702868, 37.530865. В Яндекс Картах нажмите на здание вуза: координаты будут в карточке, их можно скопировать. Пусто — карты на странице вуза нет.', max_length=50, validators=[apps.catalog.models.validate_map_point], verbose_name='Точка на карте'),
        ),
        migrations.RunPython(url_to_point, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name='university',
            name='yandex_map_url',
        ),
    ]
