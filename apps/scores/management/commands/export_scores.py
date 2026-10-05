"""Выгрузка проходных баллов и предметов программ в фикстуру, общую для всей команды.

    python manage.py export_scores
    python manage.py loaddata subjects scores      # у другого участника

В фикстуру попадают не только баллы, но и их программы и вузы: часть программ
добавлена через админку и есть не у всех. Все ссылки — естественными ключами
(slug вуза, код направления, название программы), поэтому id в базах могут не совпадать.
Направления не выгружаются: они есть у всех из data/directions.csv (import_csv).
"""
from pathlib import Path

from django.conf import settings
from django.core import serializers
from django.core.management.base import BaseCommand

from apps.catalog.models import Faculty, Program, University
from apps.scores.models import PassingScore, ProgramSubject

from .demo_scores import DEMO_SOURCE, demo_program_ids

DEFAULT_PATH = Path(settings.BASE_DIR) / "apps" / "scores" / "fixtures" / "scores.json"


class Command(BaseCommand):
    help = "Выгрузить проходные баллы и предметы программ (с их вузами и программами) в фикстуру"

    def add_arguments(self, parser):
        parser.add_argument("-o", "--output", default=str(DEFAULT_PATH), help="Куда сохранить JSON")

    def handle(self, *args, **options):
        # Демо-данные (manage.py demo_scores) не выгружаем: они выдуманы и есть у всех через команду
        demo_ids = demo_program_ids()
        scores = list(
            PassingScore.objects.exclude(source_url=DEMO_SOURCE)
            .select_related("program__university", "program__direction")
        )
        subjects = list(
            ProgramSubject.objects.exclude(program_id__in=demo_ids)
            .select_related("program__university", "program__direction", "subject")
        )

        program_ids = {s.program_id for s in scores} | {s.program_id for s in subjects}
        programs = list(Program.objects.filter(id__in=program_ids).select_related("university", "direction"))
        universities = list(University.objects.filter(programs__id__in=program_ids).distinct())
        faculties = list(Faculty.objects.filter(programs__id__in=program_ids).distinct().select_related("university"))

        # Порядок важен: вуз раньше факультетов, факультет раньше программ, программа — раньше баллов
        objects = universities + faculties + programs + subjects + scores
        data = serializers.serialize(
            "json", objects, indent=2, ensure_ascii=False,
            use_natural_foreign_keys=True, use_natural_primary_keys=True,
        )
        Path(options["output"]).write_text(data + "\n", encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(
            f"Сохранено в {options['output']}: вузов {len(universities)}, факультетов {len(faculties)}, "
            f"программ {len(programs)}, "
            f"предметов программ {len(subjects)}, баллов {len(scores)}"
        ))
