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
    """Indique aux gabarits si l'envoi d'e-mails est configuré sur le serveur."""
    from django.conf import settings

    return {"email_configured": bool(getattr(settings, "EMAIL_CONFIGURED", False))}
