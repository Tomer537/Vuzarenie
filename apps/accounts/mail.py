"""Письма сайта: текстовая версия + HTML-карточка в стиле сайта.

Шаблоны лежат парами: <имя>.txt и <имя>.html (templates/accounts/emails/).
Клиенты, которые не показывают HTML, увидят текст.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger(__name__)


def send_site_mail(subject, template, context, recipient):
    """template — путь без расширения, например "accounts/emails/register_code"."""
    context = {
        **context,
        # Картинки и ссылки в письме должны быть абсолютными; локально (DOMAIN пуст) — без логотипа
        "site_url": f"https://{settings.DOMAIN}" if settings.DOMAIN else "",
        "site_host": settings.DOMAIN,
    }
    text = render_to_string(f"{template}.txt", context)
    html = render_to_string(f"{template}.html", context)

    message = EmailMultiAlternatives(subject, text, None, [recipient])
    message.attach_alternative(html, "text/html")
    try:
        message.send()
    except Exception:
        # Почтовый антиспам (Яндекс: 554) может отклонить именно HTML.
        # Код важнее красоты: повторяем простым текстом. Если и он не уйдёт — ошибка пойдёт выше.
        logger.exception("HTML-письмо не отправилось, пробуем текстом")
        EmailMultiAlternatives(subject, text, None, [recipient]).send()
