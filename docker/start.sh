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

# --no-control-socket: служебный сокет gunicornc (с 25.1) лежит в $HOME/.gunicorn, а у appuser домашней папки нет
# (/nonexistent, см. Dockerfile) — без флага в логе при каждом старте «Failed to start control socket»
exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --no-control-socket \
    --workers "${GUNICORN_WORKERS:-3}" \
    --timeout 60 \
    --access-logfile -
