from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .models import Notification


@login_required
def notification_list(request):
    notifications = request.user.notifications.select_related("actor", "actor__profile")
    unread = notifications.filter(is_read=False).count()
    context = {"notifications": notifications[:100], "unread": unread}
    return render(request, "notifications/list.html", context)


@login_required
def mark_all_read(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect("notifications")
