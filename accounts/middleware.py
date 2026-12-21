"""Contrôle central de la double authentification des administrateurs.

Tant qu'un compte staff/superutilisateur n'a pas validé son code à 6 chiffres
pendant la session, tout le site (y compris /admin/ et les statistiques) lui
est refusé et il est renvoyé vers la page de vérification.
"""
from django.shortcuts import redirect


class TwoFactorMiddleware:
    EXEMPT_PREFIXES = (
        "/static/",
        "/media/",
        "/sante/",
        "/favicon",
        "/connexion/",
        "/deconnexion/",
        "/inscription/",
        "/admin/login/",
        "/admin/logout/",
        "/admin/jsi18n/",
        "/jsi18n/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and (
            user.is_staff or user.is_superuser
        ):
            if not request.session.get("lu_2fa_ok"):
                path = request.path_info or "/"
                if not path.startswith(self.EXEMPT_PREFIXES):
                    try:
                        profile = user.profile
                        enabled = bool(profile.totp_enabled and profile.totp_secret)
                    except Exception:
                        enabled = False
                    return redirect("two_factor_verify" if enabled else "two_factor_setup")
        return self.get_response(request)
