from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("explorer/", views.explore, name="explore"),
    path("recherche/", views.search, name="search"),
    path("p/nouveau/", views.post_create, name="post_create"),
    path("p/enregistrees/", views.saved_posts, name="saved_posts"),
    path("p/<int:pk>/", views.post_detail, name="post_detail"),
    path("p/<int:pk>/reaction/", views.react, name="react"),
    path("p/<int:pk>/commenter/", views.add_comment, name="add_comment"),
    path("p/<int:pk>/partager/", views.share_post, name="share_post"),
    path("p/<int:pk>/enregistrer/", views.toggle_save, name="toggle_save"),
    path("p/<int:pk>/supprimer/", views.delete_post, name="delete_post"),
]
