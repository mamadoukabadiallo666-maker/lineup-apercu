from django.urls import path

from . import views

urlpatterns = [
    path("notifications/", views.notification_list, name="notifications"),
    path("notifications/tout-lu/", views.mark_all_read, name="notifications_read_all"),
    path("notifications/sondage/", views.unread_poll, name="notifications_poll"),
    path("notifications/appareil/", views.register_device, name="register_device"),
]
