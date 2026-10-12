"""Справочник особенностей. Коды совпадают с правилами поиска в apps/sources/features.py."""
from django.db import migrations

FEATURES = [
    (
        "secrecy", "Допуск к гостайне",
        "Во время учёбы оформляют допуск к сведениям, составляющим государственную тайну. С допуском выезд "
        "за границу может быть ограничен — во время учёбы и после. Подробности — в документе вуза по ссылке.",
    ),
    (
        "military", "Военный учебный центр",
        "Можно параллельно с учёбой пройти военную подготовку в военном учебном центре вуза.",
    ),
    (
        "medical", "Обязательный медосмотр",
        "Перед поступлением нужно пройти медицинский осмотр: есть требования к здоровью.",
    ),
    (
        "target", "Целевое обучение",
        "Есть места по договору с работодателем: он оплачивает или поддерживает учёбу, а выпускник работает у него.",
    ),
]


def add(apps, schema_editor):
    Feature = apps.get_model("sources", "Feature")
    for code, name, description in FEATURES:
        Feature.objects.update_or_create(code=code, defaults={"name": name, "description": description})


def remove(apps, schema_editor):
    apps.get_model("sources", "Feature").objects.filter(code__in=[f[0] for f in FEATURES]).delete()


class Migration(migrations.Migration):
    dependencies = [("sources", "0001_initial")]
    operations = [migrations.RunPython(add, remove)]
