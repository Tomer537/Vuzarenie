"""Распределение областей по типам из визуального плана v3 (4.4). Дальше правится в админке."""
from django.db import migrations

MAIN_TYPE = {
    "physics": "investigative", "chemistry": "investigative",
    "biology": "investigative", "medicine": "investigative",
    "engineering": "realistic", "architecture": "realistic", "it": "realistic",
    "design": "artistic", "media": "artistic", "philology": "artistic",
    "psychology": "social", "history": "social",
    "management": "enterprising", "law": "enterprising",
    "economics": "conventional", "math": "conventional",
}


def forward(apps, schema_editor):
    InterestArea = apps.get_model("quiz", "InterestArea")
    InterestType = apps.get_model("quiz", "InterestType")
    types = {t.code: t for t in InterestType.objects.all()}
    for area in InterestArea.objects.all():
        code = MAIN_TYPE.get(area.code)
        if code in types:
            area.main_type = types[code]
            area.save(update_fields=["main_type"])


class Migration(migrations.Migration):

    dependencies = [
        ("quiz", "0004_interestarea_main_type"),
    ]

    operations = [
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
