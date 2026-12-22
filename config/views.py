"""Vues techniques du projet LineUp."""
from django.contrib.auth import get_user_model
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import render


def health(request):
    """État du service et de la base permanente Neon, utilisés par Render et Cloudflare."""
    if request.GET.get("source") == "backup":
        try:
            import threading

            from accounts.backup import maybe_run_daily_backup

            threading.Thread(target=maybe_run_daily_backup, daemon=True).start()
        except Exception:
            pass
    payload = {"status": "ok", "service": "lineup", "ui": "groups-8"}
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
    if request.GET.get("backup_status") == "1":
        try:
            import re

            from django.core.cache import cache

            from accounts.models import BackupRecord

            last = BackupRecord.objects.order_by("-created_at").first()
            info = {"last_error": cache.get("lu-backup-error") or ""}
            if last:
                detail = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]", last.detail or "")
                info.update({
                    "status": last.status,
                    "size_bytes": last.size_bytes,
                    "created_at": last.created_at.isoformat(),
                    "detail": detail[:300],
                })
            payload["backup"] = info
        except Exception as exc:
            payload["backup"] = {"diagnostic_error": str(exc)[:200]}
    return JsonResponse(payload)


def privacy(request):
    """Politique de confidentialité publique de LineUp (obligatoire pour le Play Store)."""
    return render(request, "legal/privacy.html")
