from django.urls import path

from . import views

urlpatterns = [
    path("interests/save/", views.interests_save, name="interests_save"),
]
