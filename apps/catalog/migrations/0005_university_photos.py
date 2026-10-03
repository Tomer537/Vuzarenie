import apps.catalog.models
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0004_university_map_point'),
    ]

    operations = [
        migrations.AddField(
            model_name='university',
            name='yandex_maps_url',
            field=models.URLField(blank=True, help_text='Только для сбора фото (python manage.py fetch_photos). Найди вуз на yandex.ru/maps, открой карточку и скопируй ссылку из адресной строки — вида https://yandex.ru/maps/org/<имя>/<цифры>/. Пусто — фото не собираются.', max_length=500, verbose_name='Организация на Яндекс Картах'),
        ),
        migrations.CreateModel(
            name='UniversityPhoto',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('image', models.ImageField(upload_to=apps.catalog.models.photo_upload_to, verbose_name='Фото')),
                ('source_key', models.CharField(blank=True, max_length=200, verbose_name='Ключ у источника')),
                ('source_url', models.URLField(blank=True, max_length=500, verbose_name='Откуда взято')),
                ('position', models.PositiveSmallIntegerField(default=0, verbose_name='Порядок')),
                ('is_visible', models.BooleanField(default=True, help_text='Сними галочку, если фото неудачное: команда не скачает его снова.', verbose_name='Показывать')),
                ('fetched_at', models.DateTimeField(auto_now_add=True, verbose_name='Скачано')),
                ('university', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='photos', to='catalog.university', verbose_name='Вуз')),
            ],
            options={
                'verbose_name': 'фото вуза',
                'verbose_name_plural': 'фото вузов',
                'ordering': ['university', 'position', 'id'],
                'constraints': [models.UniqueConstraint(condition=models.Q(('source_key', ''), _negated=True), fields=('university', 'source_key'), name='unique_university_photo_source')],
            },
        ),
    ]
