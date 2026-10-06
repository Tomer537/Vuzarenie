from django.contrib.auth import views as auth_views
from django.urls import path

from . import views
from .forms import LoginForm

urlpatterns = [
    path("register/", views.register, name="register"),
    path("register/confirm/", views.register_confirm, name="register_confirm"),
    path("register/confirm/resend/", views.register_resend, name="register_resend"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("password/reset/", views.password_reset, name="password_reset"),
    path("password/reset/confirm/", views.password_reset_confirm, name="password_reset_confirm"),
    path("password/reset/confirm/resend/", views.password_reset_resend, name="password_reset_resend"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),  # только POST
    path("profile/", views.profile, name="profile"),
    path("profile/edit/", views.profile_edit, name="profile_edit"),  # настройки профиля
    path("profile/email/", views.profile_email, name="profile_email"),
    path("profile/email/confirm/", views.profile_email_confirm, name="profile_email_confirm"),
    path("profile/email/confirm/resend/", views.profile_email_resend, name="profile_email_resend"),
    path("profile/password/", views.profile_password, name="profile_password"),
    path("profile/delete/", views.profile_delete, name="profile_delete"),
    path("privacy/", views.privacy, name="privacy"),
    path("about/", views.about, name="about"),
    path("terms/", views.terms, name="terms"),
    path("consent/", views.consent, name="consent"),
    path("university/<slug:slug>/like/", views.toggle_favorite, name="toggle_favorite"),
]
