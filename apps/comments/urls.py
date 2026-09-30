from django.urls import path

from . import views

urlpatterns = [
    path("university/<slug:slug>/comment/", views.add_comment, name="add_comment"),
    path("comments/<int:pk>/edit/", views.edit_comment, name="edit_comment"),
    path("comments/<int:pk>/delete/", views.delete_comment, name="delete_comment"),
]
