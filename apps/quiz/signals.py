from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .models import QuizResult
from .services import SESSION_KEY


@receiver(user_logged_in)
def save_guest_result(sender, request, user, **kwargs):
    """Гость прошёл тест, потом вошёл или зарегистрировался: сохраняем результат в профиль.

    Сигнал user_logged_in отправляет сам Django при любом входе,
    в том числе при login() сразу после регистрации.
    """
    scores = request.session.pop(SESSION_KEY, None)
    if scores:
        QuizResult.objects.create(user=user, scores=scores)
