from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET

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


@require_GET
def unread_poll(request):
    """Réponse compacte pour les notifications de l'application Android."""
    if not request.user.is_authenticated:
        return JsonResponse({"authenticated": False, "unread": 0, "latest": ""})
    unread = Notification.objects.filter(
        recipient=request.user, is_read=False
    ).select_related("actor", "actor__profile")
    count = unread.count()
    latest = unread.order_by("-created_at").first()
    text = latest.text if latest is not None else ""
    if latest is not None and latest.actor is not None:
        actor_name = latest.actor.profile.name
        if actor_name and actor_name not in text:
            text = f"{actor_name} : {text}"
    return JsonResponse(
        {
            "authenticated": True,
            "unread": count,
            "latest": text[:200],
            "kind": latest.kind if latest is not None else "",
        }
    )
