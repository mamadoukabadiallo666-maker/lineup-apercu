from django.urls import path

from . import views

urlpatterns = [
    path("statuts/", views.story_list, name="story_list"),
    path("statuts/nouveau/", views.story_create, name="story_create"),
    path("statuts/<int:pk>/", views.story_detail, name="story_detail"),
    path("statuts/<int:pk>/vu/", views.story_seen, name="story_seen"),
    path("statuts/<int:pk>/reaction/", views.story_react, name="story_react"),
    path("statuts/<int:pk>/repondre/", views.story_reply, name="story_reply"),
    path("statuts/<int:pk>/supprimer/", views.story_delete, name="story_delete"),
    path("statuts/<int:pk>/spectateurs/", views.story_viewers, name="story_viewers"),
]
