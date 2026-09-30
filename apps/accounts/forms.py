from django import forms
from django.contrib.auth.forms import (
    AdminUserCreationForm,
    AuthenticationForm,
    UserChangeForm,
    UserCreationForm,
)
from django.urls import reverse
from django.utils.safestring import mark_safe

from .models import User


# --- Формы для админки ---

class UserCreationAdminForm(AdminUserCreationForm):
    class Meta:
        model = User
        fields = ("email",)


class UserChangeAdminForm(UserChangeForm):
    class Meta:
        model = User
        fields = ("email",)


# --- Формы для сайта ---

class LoginForm(AuthenticationForm):
    """Вход. Поле называется username, но из-за USERNAME_FIELD в нём email."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"
        self.fields["username"].widget = forms.EmailInput(
            attrs={"autocomplete": "email", "autofocus": True}
        )


class RegisterForm(UserCreationForm):
    """Регистрация: email, пароль дважды и обязательное согласие."""

    consent = forms.BooleanField(
        required=True,
        error_messages={"required": "Без согласия зарегистрироваться нельзя."},
    )

    class Meta:
        model = User
        fields = ("email",)
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Ссылку строим здесь, а не при импорте модуля: иначе reverse()
        # срабатывает до загрузки адресов и получается циклический импорт.
        self.fields["consent"].label = mark_safe(
            f'Согласен с <a href="{reverse("privacy")}" target="_blank">'
            "политикой обработки данных</a>"
        )
