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
    path("p/<int:pk>/destinations-partage/", views.share_targets, name="share_targets"),
    path("p/<int:pk>/enregistrer/", views.toggle_save, name="toggle_save"),
    path("p/<int:pk>/supprimer/", views.delete_post, name="delete_post"),
    path("souvenirs/", views.memories, name="memories"),
    path("reels/", views.reels, name="reels"),
    path("reels/nouveau/", views.reel_create, name="reel_create"),
    path("reels/<int:pk>/like/", views.reel_like, name="reel_like"),
    path("reels/<int:pk>/reaction/", views.reel_react, name="reel_react"),
    path("reels/<int:pk>/commenter/", views.reel_comment, name="reel_comment"),
    path("reels/<int:pk>/supprimer/", views.reel_delete, name="reel_delete"),
    path("direct/", views.live_list, name="live_list"),
    path("direct/nouveau/", views.live_create, name="live_create"),
    path("direct/<int:pk>/animer/", views.live_host, name="live_host"),
    path("direct/<int:pk>/segment/", views.live_clip, name="live_clip"),
    path("direct/<int:pk>/fin/", views.live_end, name="live_end"),
    path("direct/<int:pk>/", views.live_watch, name="live_watch"),
    path("direct/<int:pk>/etat/", views.live_state, name="live_state"),
    path("direct/<int:pk>/commentaires/", views.live_comments, name="live_comments"),
    path("direct/<int:pk>/commenter/", views.live_comment, name="live_comment"),
]
