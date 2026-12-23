"""Variables de langue disponibles dans tous les gabarits."""
from .i18n import DEFAULT_LANGUAGE, all_languages, language_info


def ui_language(request):
    code = getattr(request, "lineup_language", DEFAULT_LANGUAGE)
    info = language_info(code)
    return {
        "ui_language": code,
        "ui_language_info": info,
        "ui_languages": all_languages(),
        "ui_language_dir": "rtl" if info.get("rtl") else "ltr",
    }


def email_status(request):
    """Indique aux gabarits si l'envoi d'e-mails est actif (configuré dans l'administration)."""
    try:
        from config.mail_backend import get_mail_config

        return {"email_configured": bool(get_mail_config())}
    except Exception:
        return {"email_configured": False}


def monitor_badge(request):
    """Cloche de surveillance : nombre d'alertes de securite non traitees, pour les admins seulement."""
    try:
        user = getattr(request, "user", None)
        if user is None or not getattr(user, "is_authenticated", False):
            return {"monitor_alerts": 0}
        if not (user.is_staff or user.is_superuser):
            return {"monitor_alerts": 0}
        path = getattr(request, "path", "") or ""
        if not (path.startswith("/administration") or path.startswith("/admin")):
            return {"monitor_alerts": 0}
        from django.core.cache import cache

        cached = cache.get("lu-mon-alert-badge")
        if cached is not None:
            return {"monitor_alerts": int(cached)}
        from .models import SecurityEvent

        count = SecurityEvent.objects.filter(acknowledged=False).count()
        cache.set("lu-mon-alert-badge", count, 30)
        return {"monitor_alerts": count}
    except Exception:
        return {"monitor_alerts": 0}
