#!/bin/sh
# Сбор новостей вузов по расписанию (по умолчанию раз в 3 часа).

# Ждём, пока сервис server применит миграции
until python manage.py migrate --check >/dev/null 2>&1; do
    sleep 10
done

while true; do
    python manage.py fetch_news || echo "fetch_news завершился с ошибкой, попробуем в следующий раз"
    sleep "${NEWS_INTERVAL:-10800}"
done
