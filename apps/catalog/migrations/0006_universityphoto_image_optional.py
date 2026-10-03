import apps.catalog.models
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0005_university_photos'),
    ]

    operations = [
        migrations.AlterField(
            model_name='universityphoto',
            name='image',
            field=models.ImageField(blank=True, upload_to=apps.catalog.models.photo_upload_to, verbose_name='Файл фото'),
        ),
    ]
