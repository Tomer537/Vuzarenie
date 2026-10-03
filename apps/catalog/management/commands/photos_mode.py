"""Режим fetch_photos по умолчанию — чтобы не писать флаг каждый раз.

    python manage.py photos_mode             # показать текущий режим
    python manage.py photos_mode download    # по умолчанию скачивать файлы в media/
    python manage.py photos_mode links       # по умолчанию только ссылки на Яндекс

Команда записывает строку PHOTOS_MODE=… в .env в корне проекта (создаст файл, если его нет).
.env у каждого свой и в git не попадает, так что режим меняется только на этом компьютере.
На сервере (Docker) .env правится руками, после правки: docker compose up -d
"""
import re

from django.conf import settings
from django.core.management.base import BaseCommand

MODES = {"links": "только ссылки на Яндекс", "download": "скачивать файлы в media/"}
LINE_RE = re.compile(r"^\s*#?\s*PHOTOS_MODE\s*=.*$", re.M)  # строка PHOTOS_MODE=…, даже закомментированная


class Command(BaseCommand):
    help = "Показать или поменять режим fetch_photos по умолчанию (links / download)"

    def add_arguments(self, parser):
        parser.add_argument("mode", nargs="?", choices=MODES, help="links или download")

    def handle(self, *args, **options):
        mode = options["mode"]
        if not mode:
            current = settings.PHOTOS_MODE
            self.stdout.write(f"Сейчас: {current} — {MODES[current]}")
            self.stdout.write("Поменять: python manage.py photos_mode links | download")
            return

        env_path = settings.BASE_DIR / ".env"
        text = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
        line = f"PHOTOS_MODE={mode}"
        if LINE_RE.search(text):
            text = LINE_RE.sub(line, text, count=1)
        else:
            text = (text.rstrip("\n") + "\n" if text else "") + line + "\n"
        env_path.write_text(text, encoding="utf-8")

        self.stdout.write(self.style.SUCCESS(f"Готово: по умолчанию {mode} — {MODES[mode]} (записано в .env)"))
