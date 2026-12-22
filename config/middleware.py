"""Middlewares propres à LineUp."""
from django.core.cache import cache
from django.http import HttpResponse


class CloudflareRealIPMiddleware:
    """Restaure l'adresse réelle du visiteur quand le site est derrière Cloudflare."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        real_ip = request.META.get("HTTP_CF_CONNECTING_IP")
        if real_ip:
            request.META["REMOTE_ADDR"] = real_ip.strip()
        return self.get_response(request)


class AdminLoginThrottleMiddleware:
    """Limite les essais de connexion à l'administration Django."""

    MAX_ATTEMPTS = 10
    LOCK_SECONDS = 900

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path.rstrip("/") == "/admin/login" and request.method == "POST":
            username = (request.POST.get("username") or "").strip().lower()[:150]
            if username:
                key = f"lu-admin-fail:user:{username}"
            else:
                ip = request.META.get("REMOTE_ADDR", "")[:64]
                key = f"lu-admin-fail:ip:{ip}"
            if cache.get(key, 0) >= self.MAX_ATTEMPTS:
                return HttpResponse(
                    "Trop de tentatives. Réessayez dans 15 minutes.",
                    status=429,
                    content_type="text/plain; charset=utf-8",
                )
            response = self.get_response(request)
            if response.status_code == 200:
                try:
                    cache.set(key, cache.get(key, 0) + 1, self.LOCK_SECONDS)
                except Exception:
                    pass
            elif response.status_code in (302, 303):
                cache.delete(key)
            return response
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """Ajoute des en-têtes de protection navigateur sans casser les appels."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault(
            "Permissions-Policy",
            "camera=(self), microphone=(self), geolocation=(self), payment=()",
        )
        response.setdefault("X-Permitted-Cross-Domain-Policies", "none")
        ctype = response.get("Content-Type", "")
        if "text/html" in ctype:
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            response["Pragma"] = "no-cache"
            response["Expires"] = "0"
        return response



class InterfaceLanguageMiddleware:
    """Active la langue d'interface enregistrée dans le profil de l'utilisateur."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.utils import translation

        from accounts.i18n import DEFAULT_LANGUAGE, SUPPORTED_CODES

        code = DEFAULT_LANGUAGE
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            try:
                code = getattr(user.profile, "language", DEFAULT_LANGUAGE) or DEFAULT_LANGUAGE
            except Exception:
                code = DEFAULT_LANGUAGE
        if code not in SUPPORTED_CODES:
            code = DEFAULT_LANGUAGE
        request.lineup_language = code
        try:
            translation.activate(code)
        except Exception:
            translation.activate("fr")
        return self.get_response(request)


class PresenceMiddleware:
    """Met à jour la dernière activité de l'utilisateur connecté (au plus toutes les 25 s)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated and not request.path.startswith("/static/"):
            import time

            from django.utils import timezone

            from accounts.models import DailyActivity, Profile

            now_ts = time.time()
            last = request.session.get("_lu_presence_at")
            if not last or now_ts - float(last) > 25:
                Profile.objects.filter(user_id=user.pk).update(last_seen=timezone.now())
                request.session["_lu_presence_at"] = now_ts
                try:
                    DailyActivity.objects.get_or_create(user_id=user.pk, day=timezone.localdate())
                except Exception:
                    pass
                # Localisation : complète le pays, la ville et les coordonnées tant
                # qu'ils manquent (y compris pour les comptes créés avant le globe).
                try:
                    row = (
                        Profile.objects.filter(user_id=user.pk)
                        .values_list("country", "geo_lat")
                        .first()
                    )
                    needs_geo = bool(row) and (not row[0] or row[1] is None)
                    last_try = float(request.session.get("_lu_geo_try") or 0)
                    if needs_geo and now_ts - last_try > 1800:
                        request.session["_lu_geo_try"] = now_ts
                        from config.geo import geo_from_request

                        code, name, city, lat, lon = geo_from_request(request)
                        if code:
                            values = {"country": code, "country_name": name, "geo_city": city}
                            if lat is not None and lon is not None:
                                values["geo_lat"] = lat
                                values["geo_lon"] = lon
                            Profile.objects.filter(user_id=user.pk).update(**values)
                except Exception:
                    pass
        return self.get_response(request)


class AccountGateMiddleware:
    """Ferme tout LineUp aux visiteurs qui n'ont pas de compte connecte.

    Seules restent ouvertes les pages necessaires pour entrer ou creer son
    compte, la page de confidentialite, la sante du service et les fichiers
    de style. Toute autre adresse renvoie vers la page de connexion.
    """

    PUBLIC_PREFIXES = (
        "/static/",
        "/connexion/",
        "/inscription/",
        "/deconnexion/",
        "/mot-de-passe-oublie/",
        "/reinitialiser/",
        "/confidentialite/",
        "/sante/",
        "/favicon",
        "/admin/",
        "/notifications/sondage/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return self.get_response(request)
        path = request.path_info or "/"
        if path.startswith(self.PUBLIC_PREFIXES):
            return self.get_response(request)
        from django.contrib.auth.views import redirect_to_login

        return redirect_to_login(request.get_full_path())
