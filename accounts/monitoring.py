"""Surveillance complète de LineUp : journal d'événements, alertes, mode urgence.

Aucune action ici ne doit jamais faire tomber le site : tout est protégé par
des blocs try/except et les tables sont créées automatiquement si elles manquent.
"""
import gzip
import hashlib
import json
import os
import tempfile
import time
import traceback
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

QUOTA_BYTES = 500 * 1024 * 1024  # seuil affiché par la page Base de données (500 Mo)
_ENSURED = False


def ensure_monitor_tables():
    """Crée les tables et colonnes de surveillance si elles manquent (base Neon)."""
    global _ENSURED
    if _ENSURED:
        return True
    from django.db import connection

    from .models import MonitorEvent, MonitorSetting, SecurityEvent, ServiceSample

    try:
        existing = set(connection.introspection.table_names())
    except Exception:
        return False
    try:
        for model in (MonitorEvent, MonitorSetting, ServiceSample):
            if model._meta.db_table in existing:
                continue
            try:
                with connection.schema_editor() as editor:
                    editor.create_model(model)
            except Exception:
                pass
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "ALTER TABLE accounts_securityevent ADD COLUMN IF NOT EXISTS acknowledged boolean NOT NULL DEFAULT false"
                )
                cursor.execute(
                    "ALTER TABLE accounts_securityevent ADD COLUMN IF NOT EXISTS acknowledged_at timestamp with time zone NULL"
                )
        except Exception:
            pass
        _ENSURED = True
    except Exception:
        return False
    return True


def _safe(text, limit):
    try:
        return (str(text or ""))[:limit]
    except Exception:
        return ""


def log_monitor(kind, path="", method="", status_code=None, duration_ms=None, actor="", ip="", message="", detail=""):
    """Enregistre un événement de surveillance sans jamais lever d'erreur."""
    try:
        ensure_monitor_tables()
        from .models import MonitorEvent

        return MonitorEvent.objects.create(
            kind=_safe(kind, 12),
            path=_safe(path, 255),
            method=_safe(method, 8),
            status_code=status_code,
            duration_ms=duration_ms,
            actor=_safe(actor, 150),
            ip=_safe(ip, 64),
            message=_safe(message, 300),
            detail=_safe(detail, 6000),
        )
    except Exception:
        return None


def _request_actor(request):
    try:
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            return user.get_username(), bool(user.is_staff or user.is_superuser)
    except Exception:
        pass
    return "", False


def record_error(request, exc, status=500):
    """Note une erreur serveur (500) avec sa cause, une seule fois par minute et par page."""
    try:
        path = _safe(getattr(request, "path_info", "") or "/", 255)
        message = _safe(type(exc).__name__ + ": " + str(exc), 280)
        key = "lu-mon-err:" + hashlib.md5((path + "|" + message).encode("utf-8", "ignore")).hexdigest()
        try:
            if not cache.add(key, 1, 120):
                return None
        except Exception:
            pass
        actor, _staff = _request_actor(request)
        ip = ""
        try:
            from .security import client_ip

            ip = client_ip(request) or ""
        except Exception:
            pass
        try:
            detail = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-4500:]
        except Exception:
            detail = ""
        return log_monitor(
            "error",
            path=path,
            method=_safe(getattr(request, "method", ""), 8),
            status_code=status,
            actor=actor,
            ip=ip,
            message=message,
            detail=detail,
        )
    except Exception:
        return None


def setting_get(key, default=""):
    try:
        ensure_monitor_tables()
        from .models import MonitorSetting

        row = MonitorSetting.objects.filter(key=key).first()
        return row.value if row else default
    except Exception:
        return default


def setting_set(key, value):
    try:
        ensure_monitor_tables()
        from .models import MonitorSetting

        MonitorSetting.objects.update_or_create(key=key, defaults={"value": _safe(value, 2000)})
        return True
    except Exception:
        return False


def maintenance_on():
    """Mode urgence : le site répond « maintenance » aux visiteurs, l'administrateur garde l'accès."""
    try:
        cached = cache.get("lu-maintenance-on")
        if cached is not None:
            return bool(cached)
    except Exception:
        pass
    value = setting_get("maintenance", "0") == "1"
    try:
        cache.set("lu-maintenance-on", 1 if value else 0, 20)
    except Exception:
        pass
    return value


def set_maintenance(on):
    ok = setting_set("maintenance", "1" if on else "0")
    try:
        cache.set("lu-maintenance-on", 1 if on else 0, 20)
    except Exception:
        pass
    return ok


def sample_service(force=False):
    """Relevé de santé (au plus toutes les 5 minutes) : en ligne, latence, taille de la base."""
    try:
        if not force:
            try:
                if not cache.add("lu-svc-sample", 1, 280):
                    return None
            except Exception:
                pass
        ensure_monitor_tables()
        from django.db import connection

        from .models import ServiceSample

        ok = False
        latency = None
        db_bytes = None
        try:
            start = time.monotonic()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()
            latency = int(round((time.monotonic() - start) * 1000))
            ok = True
            if connection.vendor == "postgresql":
                try:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_database_size(current_database())")
                        row = cursor.fetchone()
                        db_bytes = int(row[0]) if row and row[0] is not None else None
                except Exception:
                    db_bytes = None
        except Exception:
            ok = False
        sample = ServiceSample.objects.create(ok=ok, latency_ms=latency, db_bytes=db_bytes)
        try:
            if cache.add("lu-svc-prune", 1, 6 * 3600):
                ServiceSample.objects.filter(created_at__lt=timezone.now() - timedelta(days=30)).delete()
        except Exception:
            pass
        if db_bytes and db_bytes >= int(QUOTA_BYTES * 0.8):
            try:
                if cache.add("lu-quota-alert", 1, 86400):
                    from .security import trigger

                    pct = int(round(db_bytes * 100 / QUOTA_BYTES))
                    trigger(
                        "quota",
                        "warning",
                        detail="La base LineUp occupe " + str(pct) + " % de l'espace surveillé (" + str(round(db_bytes / 1048576)) + " Mo sur 500 Mo).",
                        action="Alerte quota envoyée à l'administrateur",
                    )
            except Exception:
                pass
        return sample
    except Exception:
        return None


def restore_backup(uploaded):
    """Restaure une sauvegarde LineUp (.json, .gz ou le fichier .txt reçu par e-mail)."""
    from django.core.management import call_command

    raw = uploaded.read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8", errors="ignore").strip()
    data = json.loads(text)
    if not isinstance(data, list) or not data:
        raise ValueError("Le fichier ne contient pas une sauvegarde LineUp valide.")
    fd, path = tempfile.mkstemp(suffix=".json", prefix="lineup-restore-")
    os.close(fd)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        call_command("loaddata", path, verbosity=0)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    return len(data)
