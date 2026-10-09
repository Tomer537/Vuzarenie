import uuid

from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.validators import MaxValueValidator
from django.db import models
from django.conf import settings
from django.utils.crypto import salted_hmac


class UserManager(BaseUserManager):
    """Создаёт пользователей по email вместо username."""
    use_in_migrations = True

    def _create_user(self, email, password, **extra_fields):
        if not email:
            raise ValueError("Нужно указать email")
        email = self.normalize_email(email)
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # пароль хранится только в виде хеша
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        if not extra_fields["is_staff"] or not extra_fields["is_superuser"]:
            raise ValueError("У суперпользователя is_staff и is_superuser должны быть True")
        return self._create_user(email, password, **extra_fields)


class User(AbstractUser):
    two_factor_enabled = models.BooleanField("Вход с кодом по почте", default=False)
    two_factor_version = models.PositiveIntegerField(default=0, editable=False)
    username = None  # убираем поле логина
    email = models.EmailField("Email", unique=True)
    name = models.CharField(
        "Имя на сайте", max_length=30, blank=True,
        help_text="Показывается у комментариев. Email другим пользователям не виден.",
    )
    # Индивидуальные достижения (золотой значок ГТО, аттестат с отличием, сочинение…):
    # вуз добавляет их к сумме ЕГЭ, всего не больше 10 баллов
    bonus_points = models.PositiveSmallIntegerField(
        "Баллы за достижения", default=0, validators=[MaxValueValidator(10)],
        help_text="От 0 до 10. Прибавляются к сумме ЕГЭ при подборе.",
    )

    USERNAME_FIELD = "email"  # вход по email
    REQUIRED_FIELDS = []      # createsuperuser спросит только email и пароль

    objects = UserManager()

    def _get_session_auth_hash(self, secret=None):
        original = super()._get_session_auth_hash(secret=secret)
        # Preserve existing sessions for users who have never enabled 2FA.
        # Changing the setting invalidates other sessions just like a password change.
        if not self.two_factor_enabled and self.two_factor_version == 0:
            return original
        value = f"{original}:{self.two_factor_version}:{int(self.two_factor_enabled)}"
        return salted_hmac("accounts.email_2fa", value, secret=secret, algorithm="sha256").hexdigest()

    class Meta:
        verbose_name = "пользователь"
        verbose_name_plural = "пользователи"

    def __str__(self):
        return self.email

    @property
    def display_name(self):
        """Имя для показа на сайте. Если имя не задано, первые буквы почты: «da***»."""
        return self.name or f"{self.email.split('@')[0][:2]}***"


class TwoFactorChallenge(models.Model):
    """One short-lived challenge per user; verification is locked and single-use."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    token = models.UUIDField(default=uuid.uuid4, unique=True)
    purpose = models.CharField(max_length=10)
    email = models.EmailField()
    auth_hash = models.CharField(max_length=64)
    code_hash = models.CharField(max_length=64)
    sent_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    consumed = models.BooleanField(default=False)


class Favorite(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,      # ссылка на нашего User через настройку
        on_delete=models.CASCADE,      # удалили пользователя, удалились его лайки
        related_name="favorites",      # user.favorites.all()
        verbose_name="Пользователь",
    )
    university = models.ForeignKey(
        "catalog.University",          # строкой, чтобы не импортировать модель
        on_delete=models.CASCADE,
        related_name="favorites",      # university.favorites.count()
        verbose_name="Вуз",
    )
    created_at = models.DateTimeField("Добавлено", auto_now_add=True)

    class Meta:
        verbose_name = "лайк"
        verbose_name_plural = "лайки"
        ordering = ["-created_at"]     # свежие сверху
        constraints = [
            models.UniqueConstraint(   # один лайк на пару «пользователь + вуз»
                fields=["user", "university"],
                name="unique_favorite_per_user_university",
            )
        ]

    def __str__(self):
        return f"{self.user} → {self.university}"
