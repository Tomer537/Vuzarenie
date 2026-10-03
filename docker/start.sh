#!/bin/sh
# Запуск сайта: миграции → (по желанию) суперпользователь → gunicorn.
set -e

python manage.py migrate --noinput

# Если в .env заданы DJANGO_SUPERUSER_EMAIL и DJANGO_SUPERUSER_PASSWORD —
# админ создаётся при первом запуске. Если он уже есть, ничего не происходит.
if [ -n "$DJANGO_SUPERUSER_EMAIL" ] && [ -n "$DJANGO_SUPERUSER_PASSWORD" ]; then
    python manage.py createsuperuser --noinput >/dev/null 2>&1 \
        && echo "Создан суперпользователь $DJANGO_SUPERUSER_EMAIL" || true
fi

exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout 60 \
    --access-logfile -
