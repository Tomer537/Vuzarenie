from django import forms
from django.contrib.auth import password_validation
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


class CodeForm(forms.Form):
    """Ввод 6-значного кода из письма."""

    code = forms.CharField(label="Код из письма", max_length=20)

    def clean_code(self):
        code = "".join(self.cleaned_data["code"].split())  # «123 456» тоже примем
        if not code.isdigit() or len(code) != 6:
            raise forms.ValidationError("Введите 6 цифр из письма.")
        return code


class PasswordResetRequestForm(forms.Form):
    """«Забыли пароль», шаг 1: почта."""

    email = forms.EmailField(label="Email")


class PasswordResetCodeForm(CodeForm):
    """«Забыли пароль», шаг 2: код из письма и новый пароль дважды."""

    password1 = forms.CharField(label="Новый пароль", strip=False)
    password2 = forms.CharField(label="Повторите пароль", strip=False)

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user  # нужен валидатору «пароль похож на email/имя»; может быть None

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2:
            if p1 != p2:
                self.add_error("password2", "Пароли не совпадают.")
            else:
                # Те же правила, что при регистрации (AUTH_PASSWORD_VALIDATORS в settings)
                try:
                    password_validation.validate_password(p1, self.user)
                except forms.ValidationError as error:
                    self.add_error("password1", error)
        return cleaned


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
