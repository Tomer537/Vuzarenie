from django.db import migrations, models


class Migration(migrations.Migration):
    """Поле code у области. Отдельно от 0002: там удаляются строки этой таблицы."""

    dependencies = [
        ("quiz", "0002_v2_codes"),
    ]

    operations = [
        migrations.AddField(
            model_name="interestarea",
            name="code",
            field=models.SlugField(default="", max_length=20, unique=True, verbose_name="Код"),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="interestarea",
            name="group_codes",
            field=models.CharField(
                help_text="Через запятую: группы (09, 10) или точные коды (38.03.01)",
                max_length=200, verbose_name="Группы и направления",
            ),
        ),
    ]
