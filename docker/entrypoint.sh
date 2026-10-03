#!/bin/sh
# Общий вход для всех контейнеров приложения (server и news).
set -e

# Если SECRET_KEY не задан в .env — создаём его один раз и храним в томе appdata,
# чтобы после перезапуска контейнеров пользователей не разлогинивало.
if [ -z "$SECRET_KEY" ]; then
    KEY_FILE=/app/var/secret_key
    if [ ! -s "$KEY_FILE" ]; then
        TMP="$KEY_FILE.$$"
        python -c "import secrets; print(secrets.token_urlsafe(50))" > "$TMP"
        ln "$TMP" "$KEY_FILE" 2>/dev/null || true  # ln атомарен: при гонке выиграет один ключ
        rm -f "$TMP"
    fi
    SECRET_KEY=$(cat "$KEY_FILE")
    export SECRET_KEY
fi

exec "$@"
