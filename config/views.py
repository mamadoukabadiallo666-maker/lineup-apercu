"""Vues techniques du projet LineUp."""
from django.contrib.auth import get_user_model
from django.db import connection
from django.http import JsonResponse


def health(request):
    """Etat du service et de la base permanente Neon, utilise par Render et Cloudflare."""
    payload = {"status": "ok", "service": "lineup"}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        payload["database"] = "ok"
        payload["engine"] = connection.vendor
        payload["persistent"] = connection.vendor != "sqlite"
        payload["users"] = get_user_model().objects.count()
        payload["admin_ready"] = get_user_model().objects.filter(is_superuser=True).exists()
    except Exception:
        payload["status"] = "degraded"
        payload["database"] = "unavailable"
        return JsonResponse(payload, status=503)
    return JsonResponse(payload)
