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
                try:
                    from accounts.security import client_ip, trigger

                    ip = client_ip(request)
                    if ip and not cache.get("lu-sec-adminalarm:" + ip):
                        cache.set("lu-sec-adminalarm:" + ip, 1, 600)
                        trigger(
                            "admin_brute",
                            "critical",
                            request=request,
                            detail="Plus de 10 essais de connexion sur l'administration (compte " + (username or "inconnu") + ")",
                            block_minutes=1440,
                            username=username,
                            ip=ip,
                        )
                except Exception:
                    pass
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
                try:
                    from accounts.security import client_ip, trigger

                    ip = client_ip(request)
                    if ip:
                        fails = _security_counter("lu-sec-adminip:" + ip, 900)
                        if fails == 5:
                            trigger(
                                "admin_brute",
                                "critical",
                                request=request,
                                detail="5 essais de mot de passe rates sur l'administration depuis la meme adresse",
                                block_minutes=1440,
                                username=username,
                                ip=ip,
                            )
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
        # Politique de sécurité du contenu : le navigateur ne charge que ce que LineUp autorise.
        response.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob: https:; media-src 'self' blob: https:; font-src 'self' data:; "
            "connect-src 'self' https: wss:; worker-src 'self' blob:; frame-src 'self' https:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'; object-src 'none'; manifest-src 'self'",
        )
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        response.setdefault("Cross-Origin-Resource-Policy", "same-origin")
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
        "/createurs/",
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


def _security_counter(key, seconds):
    """Compteur partage entre les processus (cache), utilise par le bouclier."""
    try:
        if cache.add(key, 1, seconds):
            return 1
        try:
            return cache.incr(key)
        except ValueError:
            cache.set(key, 1, seconds)
            return 1
    except Exception:
        return 0


class IntrusionShieldMiddleware:
    """Bouclier de securite : bloque les adresses pirates et detecte les intrusions.

    Place juste apres l'authentification. Les adresses bloquees recoivent une page
    403 immediate, sans atteindre le site. Les comportements suspects declenchent
    le blocage automatique, l'alerte e-mail et la notification administrateur.
    """

    EXEMPT_PREFIXES = ("/static/", "/favicon", "/sante/")
    BLOCK_PAGE = (
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Acces bloque - LineUp</title></head>"
        "<body style='font-family:system-ui,sans-serif;background:#0b1512;color:#eafaf4;"
        "display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0'>"
        "<div style='max-width:420px;padding:28px;text-align:center'>"
        "<h1 style='font-size:1.25rem'>Acces bloque</h1>"
        "<p style='color:#9db5ab;line-height:1.6'>Votre adresse a ete bloquee par le bouclier de "
        "securite de LineUp suite a une activite suspecte.</p>"
        "</div></body></html>"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def _hit(self, request, kind, level, ip, detail, minutes, is_admin):
        from accounts.security import trigger

        try:
            event = trigger(
                kind,
                level,
                request=request,
                detail=detail,
                block_minutes=(0 if is_admin else minutes),
                ip=ip,
            )
            return bool(event is not None and event.blocked)
        except Exception:
            return False

    def __call__(self, request):
        path = request.path_info or "/"
        if path.startswith(self.EXEMPT_PREFIXES):
            return self.get_response(request)
        from accounts.security import INJECTION_PATTERNS, SENSITIVE_PATHS, client_ip, ip_blocked

        ip = client_ip(request)
        if not ip:
            return self.get_response(request)
        try:
            if ip_blocked(ip):
                return HttpResponse(self.BLOCK_PAGE, status=403, content_type="text/html; charset=utf-8")
        except Exception:
            pass
        user = getattr(request, "user", None)
        is_admin = bool(
            user is not None
            and getattr(user, "is_authenticated", False)
            and (user.is_staff or user.is_superuser)
        )
        full = request.get_full_path()[:600] or "/"
        method = request.method or "GET"

        try:
            # 1. Code malveillant dans l'adresse (injection SQL, script, traversee de dossier)
            if INJECTION_PATTERNS.search(full):
                blocked = self._hit(
                    request,
                    "injection",
                    "critical",
                    ip,
                    "Tentative d'injection dans l'adresse demandee (" + method + " " + path[:100] + ")",
                    1440,
                    is_admin,
                )
                return HttpResponse(
                    self.BLOCK_PAGE if blocked else "Requete refusee.",
                    status=403,
                    content_type="text/html; charset=utf-8",
                )
            # 2. Recherche de failles (fichiers sensibles : wp-admin, .env, phpMyAdmin...)
            if SENSITIVE_PATHS.search(path):
                hits = _security_counter("lu-sec-scan:" + ip, 600)
                if hits >= 3:
                    self._hit(
                        request,
                        "scan",
                        "critical",
                        ip,
                        "Recherche de failles : " + str(hits) + " adresses sensibles essayees (" + path[:80] + ")",
                        1440,
                        is_admin,
                    )
                else:
                    self._hit(
                        request,
                        "scan",
                        "warning",
                        ip,
                        "Adresse sensible demandee : " + path[:120],
                        0,
                        is_admin,
                    )
                if not is_admin and ip_blocked(ip):
                    return HttpResponse(self.BLOCK_PAGE, status=403, content_type="text/html; charset=utf-8")
            # 3. Rafale de requetes
            requests_count = _security_counter("lu-sec-req:" + ip, 60)
            if requests_count == 301 and not is_admin:
                self._hit(
                    request,
                    "flood",
                    "warning",
                    ip,
                    "Rafale anormale : plus de 300 requetes en une minute",
                    15,
                    is_admin,
                )
            # 4. Telechargement massif de fichiers (vol de donnees)
            if "/media/" in path or path.startswith("/fichier") or "/fichiers/" in path:
                media_count = _security_counter("lu-sec-media:" + ip, 600)
                if media_count == 301 and not is_admin:
                    self._hit(
                        request,
                        "exfiltration",
                        "critical",
                        ip,
                        "Telechargement massif : plus de 300 fichiers en 10 minutes",
                        60,
                        is_admin,
                    )
        except Exception:
            pass

        response = self.get_response(request)
        try:
            if response.status_code == 404 and not is_admin and not path.startswith("/api"):
                missing = _security_counter("lu-sec-404:" + ip, 60)
                if missing == 41:
                    self._hit(
                        request,
                        "scan",
                        "warning",
                        ip,
                        "Exploration du site : plus de 40 adresses inexistantes en une minute",
                        30,
                        is_admin,
                    )
        except Exception:
            pass
        return response


class MonitorMiddleware:
    """Journal de surveillance : erreurs serveur, pages lentes, actions administrateur.

    Ne bloque jamais une requete : chaque enregistrement est isole dans un try/except.
    """

    EXEMPT_PREFIXES = ("/static/", "/favicon", "/media/", "/sante/")
    SLOW_MS = 2500

    def __init__(self, get_response):
        self.get_response = get_response

    def _actor(self, request):
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False):
            return user.get_username(), bool(user.is_staff or user.is_superuser)
        return "", False

    def __call__(self, request):
        import time as _mon_t

        start = _mon_t.monotonic()
        try:
            response = self.get_response(request)
        except Exception as exc:
            try:
                from accounts.monitoring import record_error

                record_error(request, exc)
                request._lu_error_logged = True
            except Exception:
                pass
            raise
        try:
            self._after(request, response, int((_mon_t.monotonic() - start) * 1000))
        except Exception:
            pass
        return response

    def process_exception(self, request, exception):
        try:
            if getattr(request, "_lu_error_logged", False):
                return None
            from accounts.monitoring import record_error

            record_error(request, exception)
            request._lu_error_logged = True
        except Exception:
            pass
        return None

    def _after(self, request, response, ms):
        path = request.path_info or "/"
        if path.startswith(self.EXEMPT_PREFIXES):
            return
        actor, staff = self._actor(request)
        from accounts.monitoring import log_monitor, record_error

        if response.status_code >= 500:
            if not getattr(request, "_lu_error_logged", False):
                record_error(request, RuntimeError("Reponse " + str(response.status_code) + " sur " + path), status=response.status_code)
            return
        ip = ""
        try:
            from accounts.security import client_ip

            ip = client_ip(request) or ""
        except Exception:
            pass
        if staff and request.method == "POST" and (path.startswith("/administration/") or path.startswith("/admin/")):
            action = ""
            try:
                action = (request.POST.get("action") or "").strip()[:60]
            except Exception:
                action = ""
            log_monitor(
                "action",
                path=path,
                method="POST",
                status_code=response.status_code,
                actor=actor,
                ip=ip,
                message="Action administrateur" + (" : " + action if action else ""),
            )
            return
        if request.method == "GET" and ms >= self.SLOW_MS:
            try:
                if cache.add("lu-mon-slow:" + path[:120], 1, 600):
                    log_monitor(
                        "slow",
                        path=path,
                        method="GET",
                        status_code=response.status_code,
                        duration_ms=ms,
                        actor=actor,
                        ip=ip,
                        message="Page lente : " + str(ms) + " ms",
                    )
            except Exception:
                pass


class MaintenanceMiddleware:
    """Mode urgence : les visiteurs voient une page « maintenance », l'administrateur garde l'acces."""

    ALLOW_PREFIXES = ("/static/", "/sante/", "/favicon", "/connexion/", "/admin/login", "/deconnexion/")
    PAGE = (
        "<!doctype html><html lang='fr'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        "<title>Maintenance - LineUp</title></head>"
        "<body style='font-family:system-ui,sans-serif;background:#0b1512;color:#eafaf4;"
        "display:flex;min-height:100vh;align-items:center;justify-content:center;margin:0'>"
        "<div style='max-width:420px;padding:28px;text-align:center'>"
        "<h1 style='font-size:1.3rem'>LineUp revient tres vite</h1>"
        "<p style='color:#9db5ab;line-height:1.6'>Le service est momentanement en maintenance. "
        "Merci de reessayer dans quelques minutes.</p>"
        "</div></body></html>"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path_info or "/"
        if path.startswith(self.ALLOW_PREFIXES):
            return self.get_response(request)
        user = getattr(request, "user", None)
        if user is not None and getattr(user, "is_authenticated", False) and (user.is_staff or user.is_superuser):
            return self.get_response(request)
        try:
            from accounts.monitoring import maintenance_on

            if maintenance_on():
                return HttpResponse(self.PAGE, status=503, content_type="text/html; charset=utf-8")
        except Exception:
            pass
        return self.get_response(request)
