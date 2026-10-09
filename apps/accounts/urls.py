from django.contrib.auth import views as auth_views
from django.urls import path

from . import views, two_factor_views

urlpatterns = [
    path("register/", views.register, name="register"),
    path("register/confirm/", views.register_confirm, name="register_confirm"),
    path("register/confirm/resend/", views.register_resend, name="register_resend"),
    path(
        "login/",
        two_factor_views.TwoFactorLoginView.as_view(),
        name="login",
    ),
    path("login/code/", two_factor_views.login_confirm, name="login_two_factor"),
    path("login/code/resend/", two_factor_views.login_resend, name="login_two_factor_resend"),
    path("profile/two-factor/", two_factor_views.settings_start, name="profile_two_factor"),
    path("profile/two-factor/confirm/", two_factor_views.settings_confirm, name="profile_two_factor_confirm"),
    path("profile/two-factor/resend/", two_factor_views.settings_resend, name="profile_two_factor_resend"),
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
