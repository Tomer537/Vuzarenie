from django.urls import path

from . import views

urlpatterns = [
    path("test/", views.quiz, name="quiz"),
    path("test/answer/", views.answer, name="quiz_answer"),
    path("test/restart/", views.restart, name="quiz_restart"),
    path("test/result/", views.result, name="quiz_result"),
]
