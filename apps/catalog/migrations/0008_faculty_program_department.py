# Факультеты вуза + у программы факультет, кафедра и описание
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0007_universityphoto_check'),
    ]

    operations = [
        migrations.CreateModel(
            name='Faculty',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('short_name', models.CharField(blank=True, help_text='Например, ИУ', max_length=30, verbose_name='Сокращение')),
                ('name', models.CharField(help_text='Например, Информатика и системы управления', max_length=255, verbose_name='Название')),
                ('position', models.PositiveSmallIntegerField(default=0, help_text='Меньше — выше в списке', verbose_name='Порядок')),
                ('university', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='faculties', to='catalog.university', verbose_name='Вуз')),
            ],
            options={
                'verbose_name': 'факультет',
                'verbose_name_plural': 'факультеты',
                'ordering': ['university', 'position', 'short_name', 'name'],
                'constraints': [models.UniqueConstraint(fields=('university', 'name'), name='faculty_unique_name')],
            },
        ),
        migrations.AddField(
            model_name='program',
            name='faculty',
            field=models.ForeignKey(blank=True, help_text='Пусто — программа без факультета (или у вуза их нет)', null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='programs', to='catalog.faculty', verbose_name='Факультет'),
        ),
        migrations.AddField(
            model_name='program',
            name='department',
            field=models.CharField(blank=True, help_text='Код и название через дефис с пробелами: «ИУ7 - Программное обеспечение ЭВМ и ИТ». На сайте дефис станет длинным тире. Пусто — не показываем', max_length=255, verbose_name='Кафедра'),
        ),
        migrations.AlterField(
            model_name='program',
            name='name',
            field=models.CharField(blank=True, help_text='Только если у вуза своё название профиля, например «Наноинженерия в машиностроении». Пусто — подставится название направления', max_length=255, verbose_name='Название программы'),
        ),
        migrations.AddField(
            model_name='program',
            name='description',
            field=models.TextField(blank=True, help_text='1–3 предложения своими словами: чему учат, кем работают. Не копировать с сайта вуза', verbose_name='Описание'),
        ),
    ]
