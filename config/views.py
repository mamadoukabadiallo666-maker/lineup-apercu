"""Vues techniques du projet LineUp."""
from django.contrib.auth import get_user_model
from django.db import connection
from django.http import JsonResponse


def health(request):
    """État du service et de la base permanente Neon, utilisés par Render et Cloudflare."""
    if request.GET.get("source") == "backup":
        try:
            import threading

            from accounts.backup import maybe_run_daily_backup

            threading.Thread(target=maybe_run_daily_backup, daemon=True).start()
        except Exception:
            pass
    payload = {"status": "ok", "service": "lineup"}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        payload["database"] = "ok"
        payload["engine"] = connection.vendor
        payload["persistent"] = connection.vendor != "sqlite"
    except Exception:
        payload["status"] = "degraded"
        payload["database"] = "unavailable"
        return JsonResponse(payload, status=503)
    return JsonResponse(payload)
