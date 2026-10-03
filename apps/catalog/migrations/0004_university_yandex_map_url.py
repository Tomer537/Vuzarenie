from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0003_direction_program'),
    ]

    operations = [
        migrations.AddField(
            model_name='university',
            name='yandex_map_url',
            field=models.URLField(blank=True, help_text='Найдите вуз на yandex.ru/maps, откройте его карточку и скопируйте адрес из адресной строки. Пусто — блока с картой на странице вуза нет.', max_length=500, verbose_name='Яндекс Карты'),
        ),
    ]
