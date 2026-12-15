from django.urls import path

from . import views

urlpatterns = [
    path("statuts/", views.story_list, name="story_list"),
    path("statuts/nouveau/", views.story_create, name="story_create"),
    path("statuts/<int:pk>/", views.story_detail, name="story_detail"),
    path("statuts/<int:pk>/spectateurs/", views.story_viewers, name="story_viewers"),
]
