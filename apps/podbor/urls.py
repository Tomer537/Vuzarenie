from django.urls import path

from . import views

urlpatterns = [
    path("podbor/", views.podbor, name="podbor"),
    path("exams/", views.exams, name="exams"),
    path("program/<int:pk>/save/", views.toggle_saved, name="toggle_saved"),
]
