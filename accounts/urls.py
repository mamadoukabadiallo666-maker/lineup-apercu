from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("inscription/", views.signup, name="signup"),
    path(
        "connexion/",
        auth_views.LoginView.as_view(template_name="accounts/login.html"),
        name="login",
    ),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("personnes/", views.people, name="people"),
    path("profil/modifier/", views.edit_profile, name="edit_profile"),
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/suivre/", views.toggle_follow, name="toggle_follow"),
]
