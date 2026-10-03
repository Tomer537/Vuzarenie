import apps.catalog.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0003_direction_program'),
    ]

    operations = [
        migrations.AddField(
            model_name='university',
            name='map_point',
            field=models.CharField(blank=True, help_text='Широта, долгота — например 55.702868, 37.530865. На openstreetmap.org: правый клик по зданию вуза → «Показать адрес», координаты будут слева. Пусто — карты на странице вуза нет.', max_length=50, validators=[apps.catalog.models.validate_map_point], verbose_name='Точка на карте'),
        ),
    ]
