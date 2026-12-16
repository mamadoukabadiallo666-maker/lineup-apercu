"""Vues techniques du projet LineUp."""
from django.db import connection
from django.http import JsonResponse


def health(request):
    """État du service et de la base, utilisé par Render et Cloudflare."""
    payload = {"status": "ok", "service": "lineup"}
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        payload["database"] = "ok"
    except Exception:
        payload["status"] = "degraded"
        payload["database"] = "unavailable"
        return JsonResponse(payload, status=503)
    return JsonResponse(payload)
