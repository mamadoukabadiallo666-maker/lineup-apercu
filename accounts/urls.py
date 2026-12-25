from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

urlpatterns = [
    path("inscription/", views.signup, name="signup"),
    path(
        "connexion/",
        views.ThrottledLoginView.as_view(),
        name="login",
    ),
    path("deconnexion/", auth_views.LogoutView.as_view(), name="logout"),
    path("connexion/2fa/", views.two_factor_verify, name="two_factor_verify"),
    path("connexion/2fa/activer/", views.two_factor_setup, name="two_factor_setup"),
    path(
        "mot-de-passe-oublie/",
        views.LineUpPasswordResetView.as_view(
            template_name="accounts/password_reset_form.html",
            email_template_name="accounts/emails/password_reset_email.txt",
            subject_template_name="accounts/emails/password_reset_subject.txt",
            success_url=reverse_lazy("password_reset_done"),
        ),
        name="password_reset",
    ),
    path(
        "mot-de-passe-oublie/envoye/",
        auth_views.PasswordResetDoneView.as_view(
            template_name="accounts/password_reset_done.html"
        ),
        name="password_reset_done",
    ),
    path(
        "reinitialiser/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="accounts/password_reset_confirm.html",
            success_url=reverse_lazy("password_reset_complete"),
        ),
        name="password_reset_confirm",
    ),
    path(
        "reinitialiser/termine/",
        auth_views.PasswordResetCompleteView.as_view(
            template_name="accounts/password_reset_complete.html"
        ),
        name="password_reset_complete",
    ),
    path("personnes/", views.people, name="people"),
    path("demandes/", views.friend_requests, name="friend_requests"),
    path(
        "demandes/<int:pk>/accepter/",
        views.accept_friend_request,
        name="accept_friend_request",
    ),
    path(
        "demandes/<int:pk>/refuser/",
        views.decline_friend_request,
        name="decline_friend_request",
    ),
    path("creer-administrateur/<str:token>/", views.creator_setup, name="creator_setup"),
    path("administration/statistiques/", views.admin_stats, name="admin_stats"),
    path("administration/statistiques/globe/", views.admin_globe, name="admin_globe"),
    path(
        "administration/statistiques/globe/donnees/",
        views.admin_globe_data,
        name="admin_globe_data",
    ),
    path(
        "administration/statistiques/pays/<str:code>/",
        views.admin_stats_country,
        name="admin_stats_country",
    ),
    path(
        "administration/statistiques/jour/<str:jour>/",
        views.admin_stats_day,
        name="admin_stats_day",
    ),
    path("administration/guide/", views.admin_guide, name="admin_guide"),
    path("administration/emails/", views.admin_email_settings, name="admin_email_settings"),
    path("administration/notifications/", views.admin_push_settings, name="admin_push_settings"),
    path("administration/sauvegarde/", views.admin_sauvegarde, name="admin_sauvegarde"),
    path("administration/base-de-donnees/", views.admin_database, name="admin_database"),
    path("administration/base-de-donnees/services/", views.admin_database_services, name="admin_database_services"),
    path("administration/securite/", views.admin_security, name="admin_security"),
    path("administration/surveillance/", views.admin_monitor, name="admin_monitor"),
    path("administration/surveillance/export/", views.admin_monitor_export, name="admin_monitor_export"),
    path(
        "administration/statistiques/<slug:section>/",
        views.admin_stats_detail,
        name="admin_stats_detail",
    ),
    path(
        "administration/statistiques/<slug:section>/<slug:value>/",
        views.admin_stats_detail,
        name="admin_stats_detail_value",
    ),
    path("tableau-de-bord/", views.profile_dashboard, name="profile_dashboard"),
    path("tableau-de-bord/<slug:section>/", views.profile_dashboard_section, name="profile_dashboard_section"),
    path("parametres/", views.settings_hub, name="settings_hub"),
    path("parametres/compte/", views.account_settings, name="account_settings"),
    path("parametres/apparence/", views.appearance_settings, name="appearance_settings"),
    path("parametres/langue/", views.language_settings, name="language_settings"),
    path("parametres/donnees-mobiles/", views.data_saver_settings, name="data_saver_settings"),
    path("en-ligne/", views.presence_ping, name="presence_ping"),
    path("en-ligne/position/", views.update_location, name="update_location"),
    path("parametres/securite/", views.password_change, name="password_change"),
    path("profil/modifier/", views.edit_profile, name="edit_profile"),
    path("u/<str:username>/", views.profile, name="profile"),
    path("u/<str:username>/suivre/", views.toggle_follow, name="toggle_follow"),
    path("u/<str:username>/ami/", views.send_friend_request, name="send_friend_request"),
    path("u/<str:username>/retirer-ami/", views.remove_friend, name="remove_friend"),
    path("u/<str:username>/bloquer/", views.toggle_block, name="toggle_block"),
    path("u/<str:username>/signaler/", views.report_user, name="report_user"),
    path("parametres/bloques/", views.blocked_users, name="blocked_users"),
    path("assistant/api/", views.assistant_api, name="assistant_api"),
    path("assistant/", views.assistant_home, name="assistant_home"),
    path("administration/assistant/", views.admin_assistant, name="admin_assistant"),
    path("administration/connexions/", views.admin_connexions, name="admin_connexions"),
    path("administration/stockage/", views.admin_storage, name="admin_storage"),
    path("notifications/sondage/stockage-prive-9c4e71b2a6f04d58/", views.stockage_demarrage, {"token": "9c4e71b2a6f04d58"}),
]
