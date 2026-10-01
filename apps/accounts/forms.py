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

    # Копируем словарь родителя и меняем один ключ. Если править
    # self.error_messages напрямую, текст поменяется и во входе в админку.
    error_messages = {
        **AuthenticationForm.error_messages,
        "invalid_login": "Неверный email или пароль. Проверьте раскладку и попробуйте ещё раз.",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].label = "Email"
        self.fields["username"].widget = forms.EmailInput(
            attrs={"autocomplete": "email", "autofocus": True}
        )


def clean_display_name(value):
    """Общая проверка имени для регистрации и профиля."""
    value = " ".join(value.split())  # убираем лишние пробелы
    if len(value) < 2:
        raise forms.ValidationError("Имя должно быть не короче 2 символов.")
    if "@" in value or "http" in value.lower():
        raise forms.ValidationError("Не указывайте в имени почту или ссылки.")
    return value


class RegisterForm(UserCreationForm):
    """Регистрация: email, имя, пароль дважды и обязательное согласие."""

    consent = forms.BooleanField(
        required=True,
        error_messages={"required": "Без согласия зарегистрироваться нельзя."},
    )

    class Meta:
        model = User
        fields = ("email", "name")
        widgets = {"email": forms.EmailInput(attrs={"autocomplete": "email", "autofocus": True})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].required = True  # в модели необязательное, но при регистрации спрашиваем
        # Ссылку строим здесь, а не при импорте модуля: иначе reverse()
        # срабатывает до загрузки адресов и получается циклический импорт.
        self.fields["consent"].label = mark_safe(
            f'Согласен с <a href="{reverse("privacy")}" target="_blank">'
            "политикой обработки данных</a>"
        )

    def clean_name(self):
        return clean_display_name(self.cleaned_data["name"])


class ProfileForm(forms.ModelForm):
    """Изменение имени в профиле."""

    class Meta:
        model = User
        fields = ("name",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].required = True

    def clean_name(self):
        return clean_display_name(self.cleaned_data["name"])
