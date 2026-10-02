from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .interests import merge_session_into_user


@receiver(user_logged_in)
def move_guest_interests(sender, request, user, **kwargs):
    """Гость отметил интересы, потом вошёл или зарегистрировался: переносим их в профиль.

    Срабатывает после переноса теста и баллов: apps.recs стоит в INSTALLED_APPS после quiz и podbor.
    """
    if request is not None:
        merge_session_into_user(request, user)
