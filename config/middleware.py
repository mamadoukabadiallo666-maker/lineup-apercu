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
            "camera=(self), microphone=(self), geolocation=(), payment=()",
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
                # Localisation : complète le pays et la ville si le profil ne les a pas encore.
                try:
                    known = (
                        Profile.objects.filter(user_id=user.pk)
                        .values_list("country", flat=True)
                        .first()
                    )
                    last_try = float(request.session.get("_lu_geo_try") or 0)
                    if not known and now_ts - last_try > 21600:
                        request.session["_lu_geo_try"] = now_ts
                        from config.geo import geo_from_request

                        code, name, city, lat, lon = geo_from_request(request)
                        if code:
                            Profile.objects.filter(user_id=user.pk).update(
                                country=code,
                                country_name=name,
                                geo_city=city,
                                geo_lat=lat,
                                geo_lon=lon,
                            )
                except Exception:
                    pass
        return self.get_response(request)
