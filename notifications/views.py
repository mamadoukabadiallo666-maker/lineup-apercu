from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from accounts.models import blocked_user_ids

from .models import Notification


@login_required
def notification_list(request):
    notifications = request.user.notifications.select_related("actor", "actor__profile")
    hidden = blocked_user_ids(request.user)
    visible = notifications.filter(Q(actor__isnull=True) | ~Q(actor_id__in=hidden))
    items = list(visible[:100])
    # Ouvrir la page des notifications les marque comme lues (le compteur se vide).
    request.user.notifications.filter(is_read=False).update(is_read=True)
    context = {"notifications": items, "unread": 0}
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
    hidden = blocked_user_ids(request.user)
    unread = Notification.objects.filter(
        recipient=request.user, is_read=False
    ).filter(Q(actor__isnull=True) | ~Q(actor_id__in=hidden)).select_related("actor", "actor__profile")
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


@login_required
@require_POST
def register_device(request):
    """Enregistre le telephone de l'utilisateur connecte pour les notifications push."""
    import json

    from .models import DeviceToken

    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except Exception:
        return JsonResponse({"ok": False, "error": "donnees invalides"}, status=400)
    token = str((data or {}).get("token") or "").strip()
    if len(token) < 20 or len(token) > 255:
        return JsonResponse({"ok": False, "error": "jeton invalide"}, status=400)
    DeviceToken.objects.update_or_create(
        token=token, defaults={"user": request.user, "platform": "android"}
    )
    return JsonResponse({"ok": True})
