from django.urls import path
from . import views

urlpatterns = [
    path("university/<slug:slug>/", views.university_detail, name="university_detail"),
    path("feed/", views.feed, name="feed"),
]