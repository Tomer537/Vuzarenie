"""Письма сайта: текстовая версия + HTML-карточка в стиле сайта.

Шаблоны лежат парами: <имя>.txt и <имя>.html (templates/accounts/emails/).
Клиенты, которые не показывают HTML, увидят текст.
"""
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string


def send_site_mail(subject, template, context, recipient):
    """template — путь без расширения, например "accounts/emails/register_code"."""
    context = {
        **context,
        # Картинки и ссылки в письме должны быть абсолютными; локально (DOMAIN пуст) — без логотипа
        "site_url": f"https://{settings.DOMAIN}" if settings.DOMAIN else "",
        "site_host": settings.DOMAIN,
    }
    message = EmailMultiAlternatives(subject, render_to_string(f"{template}.txt", context), None, [recipient])
    message.attach_alternative(render_to_string(f"{template}.html", context), "text/html")
    message.send()
