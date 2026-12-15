from django.urls import path

from . import views

urlpatterns = [
    path("discussions/", views.inbox, name="inbox"),
    path("discussions/nouveau-groupe/", views.create_group, name="create_group"),
    path("discussions/<int:pk>/", views.conversation, name="conversation"),
    path("discussions/<int:pk>/envoyer/", views.send_message, name="send_message"),
    path("discussions/<int:pk>/messages/", views.poll_messages, name="poll_messages"),
    path("discussions/<int:pk>/membre/", views.add_member, name="add_member"),
    path("messages/<int:pk>/reaction/", views.react_message, name="react_message"),
    path("messages/<int:pk>/epingle/", views.toggle_pin, name="toggle_pin"),
    path("discuter/<str:username>/", views.start_private, name="start_private"),
]
