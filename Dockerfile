# syntax=docker/dockerfile:1

ARG PYTHON_VERSION=3.13
FROM python:${PYTHON_VERSION}-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Приложение работает не от root
ARG UID=10001
RUN adduser --disabled-password --gecos "" --home /nonexistent \
    --shell /sbin/nologin --no-create-home --uid "${UID}" appuser

# Зависимости отдельным слоем: пересобираются, только если поменялся requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    --mount=type=bind,source=requirements.txt,target=requirements.txt \
    python -m pip install -r requirements.txt

# Встроенный браузер для сбора данных: страницы вузов, которые дорисовывает JavaScript (МГУ),
# vuz_scan открывает в Chromium. Ставится в общую папку, чтобы его видел appuser
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN python -m playwright install --with-deps chromium-headless-shell && chmod -R a+rX /ms-playwright

COPY --chown=appuser:appuser . .

# Статику собираем прямо в образ: на сервере её отдаёт WhiteNoise, ничего запускать не нужно.
# Переменные здесь — заглушки только для сборки, к базе collectstatic не обращается.
RUN DEBUG=0 SECRET_KEY=build-only DB_NAME=x DB_USER=x DB_PASSWORD=x \
        python manage.py collectstatic --noinput \
    && mkdir -p /app/var /app/media \
    && chown -R appuser:appuser /app/var /app/media /app/staticfiles

USER appuser

EXPOSE 8000

ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]
CMD ["sh", "/app/docker/start.sh"]
