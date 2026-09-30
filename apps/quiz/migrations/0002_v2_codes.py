"""Визуальный план v2: коды типов словами и 16 областей с полем code.

1. Коды типов R/I/A/S/E/C → realistic/investigative/… (и ключи в сохранённых результатах).
2. Старые 11 областей удаляются: новые 16 загружаются командой `loaddata quiz`.
3. Поле code у области добавляется следующей миграцией (0003).
"""
from django.db import migrations, models

NEW_CODES = {
    "R": "realistic",
    "I": "investigative",
    "A": "artistic",
    "S": "social",
    "E": "enterprising",
    "C": "conventional",
}


def forward(apps, schema_editor):
    InterestType = apps.get_model("quiz", "InterestType")
    QuizResult = apps.get_model("quiz", "QuizResult")
    InterestArea = apps.get_model("quiz", "InterestArea")

    for t in InterestType.objects.all():
        if t.code in NEW_CODES:
            t.code = NEW_CODES[t.code]
            t.save(update_fields=["code"])

    for r in QuizResult.objects.all():
        r.scores = {NEW_CODES.get(k, k): v for k, v in r.scores.items()}
        r.save(update_fields=["scores"])

    InterestArea.objects.all().delete()


def backward(apps, schema_editor):
    InterestType = apps.get_model("quiz", "InterestType")
    QuizResult = apps.get_model("quiz", "QuizResult")
    old = {v: k for k, v in NEW_CODES.items()}
    for t in InterestType.objects.all():
        if t.code in old:
            t.code = old[t.code]
            t.save(update_fields=["code"])
    for r in QuizResult.objects.all():
        r.scores = {old.get(k, k): v for k, v in r.scores.items()}
        r.save(update_fields=["scores"])


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0001_initial"),
    ]

    operations = [
        # Сначала расширяем поле: в max_length=1 слово не влезет
        migrations.AlterField(
            model_name="interesttype",
            name="code",
            field=models.CharField(max_length=20, unique=True, verbose_name="Код"),
        ),
        # Данные меняем здесь, а структуру таблицы областей — в 0003:
        # PostgreSQL не даёт в одной транзакции удалить строки и сразу менять таблицу
        migrations.RunPython(forward, backward),
    ]
