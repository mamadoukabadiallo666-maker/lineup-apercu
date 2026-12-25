from django.urls import path

from . import views

urlpatterns = [
    path("discussions/", views.inbox, name="inbox"),
    path("groupes/", views.groups_home, name="groups_home"),
    path("discussions/nouveau-groupe/", views.create_group, name="create_group"),
    path("discussions/<int:pk>/", views.conversation, name="conversation"),
    path("discussions/<int:pk>/envoyer/", views.send_message, name="send_message"),
    path("discussions/<int:pk>/messages/", views.poll_messages, name="poll_messages"),
    path("discussions/<int:pk>/frappe/", views.typing_ping, name="typing_ping"),
    path("discussions/<int:pk>/membre/", views.add_member, name="add_member"),
    path("groupes/rejoindre/<str:code>/", views.join_group, name="join_group"),
    path("discussions/<int:pk>/appel-groupe/", views.group_call, name="group_call"),
    path("discussions/<int:pk>/groupe/", views.group_info, name="group_info"),
    path("messages/<int:pk>/reaction/", views.react_message, name="react_message"),
    path("messages/<int:pk>/epingle/", views.toggle_pin, name="toggle_pin"),
    path("discuter/<str:username>/", views.start_private, name="start_private"),
    path("discussions/<int:pk>/appel/", views.start_call, name="start_call"),
    path("discussions/<int:pk>/appel-entrant/", views.incoming_call, name="incoming_call"),
    path("appels/groupe/sonnerie/", views.group_call_incoming, name="group_call_incoming"),
    path("appels/groupe/<str:room>/", views.group_call_room, name="group_call_room"),
    path("appels/groupe/<str:room>/etat/", views.group_call_state, name="group_call_state"),
    path("appels/groupe/<str:room>/signal/", views.group_call_signal, name="group_call_signal"),
    path("appels/groupe/<str:room>/quitter/", views.group_call_leave, name="group_call_leave"),
    path("appels/groupe/<str:room>/refus/", views.group_call_decline, name="group_call_decline"),
    path("appels/groupe/<str:room>/fin/", views.group_call_end, name="group_call_end"),
    path("appels/<int:call_id>/etat/", views.call_state, name="call_state"),
    path("appels/<int:call_id>/repondre/", views.call_response, name="call_response"),
    path("appels/<int:call_id>/fin/", views.end_call, name="end_call"),
    path("appels/<int:call_id>/ice/", views.call_ice, name="call_ice"),
]
