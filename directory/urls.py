from django.urls import path

from . import views

urlpatterns = [
    path("pages/", views.page_list, name="page_list"),
    path("pages/nouvelle/", views.page_create, name="page_create"),
    path("pages/<int:pk>/", views.page_detail, name="page_detail"),
    path("pages/<int:pk>/suivre/", views.toggle_page_follow, name="toggle_page_follow"),
    path("pages/<int:pk>/modifier/", views.page_edit, name="page_edit"),
    path("evenements/", views.event_list, name="event_list"),
    path("evenements/nouveau/", views.event_create, name="event_create"),
    path("evenements/<int:pk>/", views.event_detail, name="event_detail"),
    path("evenements/<int:pk>/reponse/", views.rsvp_event, name="rsvp_event"),
    path("evenements/<int:pk>/modifier/", views.event_edit, name="event_edit"),
    path("marketplace/", views.listing_list, name="listing_list"),
    path("marketplace/nouvelle/", views.listing_create, name="listing_create"),
    path("marketplace/<int:pk>/", views.listing_detail, name="listing_detail"),
    path("marketplace/<int:pk>/vendu/", views.listing_mark_sold, name="listing_mark_sold"),
    path("marketplace/<int:pk>/modifier/", views.listing_edit, name="listing_edit"),
]
