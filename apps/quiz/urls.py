from django.urls import path

from . import views

urlpatterns = [
    path("test/", views.quiz, name="quiz"),
    path("test/result/", views.result, name="quiz_result"),
]
