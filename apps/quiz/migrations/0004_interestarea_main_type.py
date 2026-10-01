import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """Тип области для цвета (визуальный план v3, раздел 4.4). Данные — в 0005."""

    dependencies = [
        ("quiz", "0003_interestarea_code"),
    ]

    operations = [
        migrations.AddField(
            model_name="interestarea",
            name="main_type",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.PROTECT,
                related_name="main_areas", to="quiz.interesttype", verbose_name="Тип для цвета",
            ),
        ),
    ]
