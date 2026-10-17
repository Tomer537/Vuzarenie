"""«Программирование и IT»: главный тип — Исследователь (docs/redesign-v5/PROMPT.md, раздел 8).

Было Практик, хотя типы области — Исследователь и Организатор; главный тип должен входить в типы области.
Меняем только прежнее значение (Практик): если тип уже правили в админке, миграция его не трогает.
Обратная операция возвращает Практика, если сейчас стоит Исследователь."""
from django.db import migrations

AREA = "it"
OLD, NEW = "realistic", "investigative"


def _switch(apps, before, after):
    InterestArea = apps.get_model("quiz", "InterestArea")
    InterestType = apps.get_model("quiz", "InterestType")
    target = InterestType.objects.filter(code=after).first()
    if target is None:  # пустая база: области и типы ещё не загружены
        return
    InterestArea.objects.filter(code=AREA, main_type__code=before).update(main_type=target)


def forward(apps, schema_editor):
    _switch(apps, OLD, NEW)


def backward(apps, schema_editor):
    _switch(apps, NEW, OLD)


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0008_alter_quizresult_confidence"),
    ]

    operations = [
        migrations.RunPython(forward, backward),
    ]
