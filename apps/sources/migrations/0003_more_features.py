"""Ещё особенности: двойной диплом, программы с зарубежными вузами; ВУЦ — и военная кафедра."""
from django.db import migrations

FEATURES = [
    (
        "double_degree", "Двойной диплом",
        "Можно получить два диплома: нашего вуза и вуза-партнёра (часто зарубежного). "
        "Условия — отбор, язык, оплата — в документе вуза по ссылке.",
    ),
    (
        "international", "Программы с зарубежными вузами",
        "Совместная или сетевая программа с зарубежным вузом, семестр или стажировка за рубежом. "
        "Подробности — в документе вуза по ссылке.",
    ),
]
MILITARY = (
    "Военный учебный центр / военная кафедра",
    "Можно параллельно с учёбой пройти военную подготовку в вузе (военный учебный центр или военная кафедра).",
)


def add(apps, schema_editor):
    Feature = apps.get_model("sources", "Feature")
    for code, name, description in FEATURES:
        Feature.objects.update_or_create(code=code, defaults={"name": name, "description": description})
    Feature.objects.filter(code="military").update(name=MILITARY[0], description=MILITARY[1])


def remove(apps, schema_editor):
    Feature = apps.get_model("sources", "Feature")
    Feature.objects.filter(code__in=[f[0] for f in FEATURES]).delete()
    Feature.objects.filter(code="military").update(
        name="Военный учебный центр",
        description="Можно параллельно с учёбой пройти военную подготовку в военном учебном центре вуза.",
    )


class Migration(migrations.Migration):
    dependencies = [("sources", "0002_features")]
    operations = [migrations.RunPython(add, remove)]
