from notifications.models import Notification

from .models import Participant


def badges(request):
    if not request.user.is_authenticated:
        return {
            "unread_notifications": 0,
            "unread_messages": 0,
            "my_conversations": [],
        }

    unread_notifications = Notification.objects.filter(
        recipient=request.user, is_read=False
    ).count()

    unread_messages = 0
    for participant in Participant.objects.filter(user=request.user):
        unread_messages += participant.conversation.unread_for(request.user)

    return {
        "unread_notifications": unread_notifications,
        "unread_messages": unread_messages,
        "my_conversations": request.user.conversations.all()[:20],
    }
