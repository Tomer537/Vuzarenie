# Запуск через Docker

Внутри четыре контейнера:

| Сервис   | Что делает |
|----------|------------|
| `server` | Django + gunicorn. При каждом старте сам применяет миграции |
| `news`   | Раз в `NEWS_INTERVAL` секунд (по умолчанию 3 часа) запускает `fetch_news` |
| `db`     | PostgreSQL 16, данные в томе `pgdata` |
| `caddy`  | Принимает запросы на 80/443, сам получает и продлевает HTTPS-сертификат |

Статика собирается при сборке образа и отдаётся через WhiteNoise.

## Локально

```bash
docker compose up -d --build
```

Сайт: http://localhost. Порт 80 должен быть свободен.

## На сервере

1. Направьте A-записи домена и `www` на IP сервера (`@` и `www` — обе: `www` Caddy перенаправляет на основной домен, и сертификат для него тоже нужен). Откройте порты 80 и 443.
2. Установите Docker: `curl -fsSL https://get.docker.com | sh`.
3. Склонируйте репозиторий и создайте в нём `.env`:

   ```
   DOMAIN=vuzorenie.ru
   DB_PASSWORD=длинный-случайный-пароль
   DJANGO_SUPERUSER_EMAIL=admin@vuzorenie.ru
   DJANGO_SUPERUSER_PASSWORD=пароль-админа
   ```

   Полный список переменных есть в `.env.example`.
4. Запустите:

   ```bash
   docker compose up -d --build
   ```

Через минуту сайт откроется на https://vuzorenie.ru.

## Обновление

```bash
git pull
docker compose up -d --build
```

Миграции применятся сами.

## Полезные команды

```bash
docker compose logs -f server                           # логи сайта
docker compose exec server python manage.py shell       # любая manage.py-команда
docker compose exec server python manage.py import_csv data/universities.csv data/directions.csv data/programs.csv
docker compose exec server python manage.py fetch_photos   # фото вузов с Яндекс Карт (ссылки; --download — файлы)
docker compose exec server python manage.py check_photos   # перепроверить собранные фото: битые прячутся, размеры заполняются
docker compose exec db pg_dump -U navigator navigator > dump.sql   # бэкап базы
```

`DB_PASSWORD` задаётся до первого запуска. Postgres записывает его, когда создаёт базу, поэтому позже поменять его через `.env` нельзя.

## Поисковики

Сайт сам отдаёт `/robots.txt`, `/sitemap.xml` (главные страницы и страница каждого вуза), описание, canonical, превью для соцсетей и иконки.
Личные страницы (вход, профиль, результат теста) закрыты от индексации. Что остаётся сделать вручную, один раз:

1. [Google Search Console](https://search.google.com/search-console): добавить ресурс «Домен» `vuzorenie.ru`, подтвердить записью TXT в DNS.
   Потом «Файлы Sitemap» → `https://vuzorenie.ru/sitemap.xml`, а на главной — «Проверка URL» → «Запросить индексирование».
2. [Яндекс Вебмастер](https://webmaster.yandex.ru): добавить сайт, подтвердить (тегом: код в `YANDEX_VERIFICATION` в `.env`, затем
   `docker compose up -d`), указать тот же sitemap.
3. Проверить: `site:vuzorenie.ru` в поиске. Первые страницы появляются через несколько дней.

Новый вуз, добавленный в админке, попадает в sitemap сам.
