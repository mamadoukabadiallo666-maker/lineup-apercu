"""Bouclier de securite de LineUp : detection d'intrusion, alerte Gmail et defense automatique.

Fonctionne sans service exterieur :
- repere les comportements suspects (mots de passe essayes en serie, recherche de
  failles, tentative d'injection, telechargement massif de fichiers, rafales) ;
- bloque l'adresse source dans la base Neon avant meme qu'elle n'atteigne le site ;
- previent l'administrateur par e-mail (Gmail via Brevo) et par notification LineUp ;
- journalise chaque incident avec sa source (adresse IP, pays, ville, appareil).
"""
import re
from datetime import timedelta
from ipaddress import ip_address

from django.core.cache import cache
from django.utils import timezone

LAST_ALERT_RESULT = {"email": False, "email_error": "", "notifications": 0, "notif_error": ""}
LAST_EVENT_ERROR = ""

KIND_LABELS = {
    "brute_force": "Mots de passe essayes en serie",
    "admin_brute": "Attaque sur l'administration",
    "scan": "Recherche de failles",
    "injection": "Tentative d'injection ou de script",
    "flood": "Rafale de requetes",
    "exfiltration": "Vol de donnees : telechargement massif",
    "admin_login": "Connexion administrateur",
    "test": "Alerte de test",
    "manual_unblock": "Déblocage manuel",
    "quota": "Quota de la base presque atteint",
}

SENSITIVE_PATHS = re.compile(
    r"(wp-admin|wp-login|wp-content|wp-includes|xmlrpc|\.env|\.git|phpmyadmin|/pma|"
    r"/vendor/|config\.php|/backup|/dump|actuator|cgi-bin|\.aws|etc/passwd|/shell|"
    r"/eval|admin\.php|\.sql|\.svn|server-status|/solr|/jenkins|/console|/db\.)",
    re.I,
)
INJECTION_PATTERNS = re.compile(
    r"(union(\s|\+|%20)+select|information_schema|<script|%3cscript|'\s*or\s*'1'\s*=\s*'1|"
    r"sleep\(|benchmark\(|xp_cmdshell|\.\./\.\./|etc/passwd|load_file\()",
    re.I,
)


def ensure_tables():
    """Cree les tables de securite si elles manquent (base Neon)."""
    from django.db import connection

    from .models import BlockedIP, SecurityEvent

    try:
        existing = set(connection.introspection.table_names())
    except Exception:
        return False
    created = False
    for model in (SecurityEvent, BlockedIP):
        if model._meta.db_table in existing:
            continue
        try:
            with connection.schema_editor() as editor:
                editor.create_model(model)
            created = True
        except Exception:
            pass
    return created


def client_ip(request):
    try:
        from config.geo import _client_ip

        return (_client_ip(request) or "").strip()[:64]
    except Exception:
        return (request.META.get("REMOTE_ADDR") or "")[:64]


def ip_is_public(ip):
    try:
        return ip_address((ip or "").strip()).is_global
    except ValueError:
        return False


def geo_for_ip(ip):
    """Pays et ville d'une adresse IP, mis en cache une journee."""
    if not ip_is_public(ip):
        return "", ""
    key = "lu-ipseen:" + ip
    try:
        cached = cache.get(key)
        if cached:
            return cached[0], cached[1]
    except Exception:
        pass
    name, city = "", ""
    try:
        from config.geo import ip_geo

        _code, name, city, _lat, _lon = ip_geo(ip)
    except Exception:
        pass
    try:
        cache.set(key, [name or "", city or ""], 86400)
    except Exception:
        pass
    return name or "", city or ""


def describe_device(user_agent):
    ua = (user_agent or "")[:255]
    low = ua.lower()
    if "lineup" in low or "okhttp" in low or "dalvik" in low:
        return "Application LineUp (Android)"
    if "iphone" in low or "ipad" in low or "cfnetwork" in low:
        return "iPhone / iPad"
    if "android" in low:
        return "Telephone Android"
    if "chrome" in low:
        return "Chrome"
    if "firefox" in low:
        return "Firefox"
    if "safari" in low:
        return "Safari"
    if any(word in low for word in ("bot", "crawler", "curl", "python", "wget", "scanner")):
        return "Robot / programme"
    if not ua:
        return "Inconnu"
    return "Navigateur"


def log_event(kind, level="warning", request=None, detail="", action="", blocked=False, username="", ip=""):
    """Enregistre un incident avec sa source. Ne leve jamais d'erreur."""
    from .models import SecurityEvent

    try:
        address = (ip or (client_ip(request) if request is not None else "") or "")[:64]
        country, city = geo_for_ip(address) if address else ("", "")
        agent = (request.META.get("HTTP_USER_AGENT", "") or "") if request is not None else ""
        path = (request.get_full_path()[:255] if request is not None else "")
        event = SecurityEvent.objects.create(
            kind=(kind or "incident")[:40],
            level=(level or "warning")[:10],
            ip=address,
            country=country[:80],
            city=city[:80],
            path=path,
            username=(username or "")[:150],
            user_agent=agent[:255],
            detail=(detail or "")[:300],
            action=(action or "")[:160],
            blocked=bool(blocked),
        )
        try:
            total = SecurityEvent.objects.count()
            if total > 2000:
                old = list(SecurityEvent.objects.order_by("-created_at").values_list("pk", flat=True)[1500:])
                SecurityEvent.objects.filter(pk__in=old).delete()
        except Exception:
            pass
        return event
    except Exception as exc:
        global LAST_EVENT_ERROR
        LAST_EVENT_ERROR = str(exc).split("\n")[0][:250]
        return None


def block_ip(ip, reason="", minutes=60, permanent=False, request=None):
    """Bloque une adresse. Ne bloque jamais un administrateur pendant sa session."""
    from .models import BlockedIP

    ip = (ip or "").strip()[:64]
    if not ip or not ip_is_public(ip):
        return None
    user = getattr(request, "user", None) if request is not None else None
    if user is not None and getattr(user, "is_authenticated", False) and (user.is_staff or user.is_superuser):
        return None
    now = timezone.now()
    try:
        row, created = BlockedIP.objects.get_or_create(
            ip=ip,
            defaults={
                "reason": (reason or "")[:200],
                "hits": 1,
                "permanent": bool(permanent),
                "blocked_until": None if permanent else now + timedelta(minutes=minutes),
            },
        )
        if not created:
            row.hits = (row.hits or 1) + 1
            if reason:
                row.reason = (reason or row.reason)[:200]
            if permanent:
                row.permanent = True
                row.blocked_until = None
            elif not row.permanent:
                row.blocked_until = now + timedelta(minutes=minutes)
            row.save()
        try:
            cache.set("lu-ipban:" + ip, True, 30)
        except Exception:
            pass
        return row
    except Exception:
        return None


def ip_blocked(ip):
    """Vrai si l'adresse est actuellement bloquee (lecture en cache 30 s)."""
    ip = (ip or "").strip()
    if not ip:
        return False
    try:
        cached = cache.get("lu-ipban:" + ip)
        if cached is not None:
            return bool(cached)
    except Exception:
        pass
    blocked = False
    try:
        from .models import BlockedIP

        now = timezone.now()
        row = BlockedIP.objects.filter(ip=ip).first()
        if row is not None:
            blocked = bool(row.permanent or row.blocked_until is None or row.blocked_until > now)
    except Exception:
        blocked = False
    try:
        cache.set("lu-ipban:" + ip, blocked, 30)
    except Exception:
        pass
    return blocked


def unblock_ip(ip):
    from .models import BlockedIP

    ip = (ip or "").strip()[:64]
    try:
        BlockedIP.objects.filter(ip=ip).delete()
    except Exception:
        pass
    try:
        cache.set("lu-ipban:" + ip, False, 120)
    except Exception:
        pass
    return True


def send_alert(event):
    """Previent l'administrateur : e-mail Gmail (Brevo) + notification dans LineUp.

    Le detail de ce qui a reussi ou echoue est garde dans LAST_ALERT_RESULT
    pour etre affiche a l'administrateur (bouton « Tester l'alerte »).
    """
    global LAST_ALERT_RESULT
    LAST_ALERT_RESULT = {"email": False, "email_error": "", "notifications": 0, "notif_error": ""}
    if event is None:
        LAST_ALERT_RESULT["email_error"] = "incident non enregistre"
        return False
    from django.contrib.auth.models import Q, User
    from django.core.mail import EmailMessage

    label = KIND_LABELS.get(event.kind, event.kind)
    source = event.ip or "source inconnue"
    where = ", ".join([part for part in [event.city, event.country] if part]) or "localisation inconnue"
    when = timezone.localtime(event.created_at).strftime("%d/%m/%Y a %H:%M") if event.created_at else ""
    sent = False
    try:
        from config.mail_backend import get_mail_config

        conf = get_mail_config()
        if not conf:
            LAST_ALERT_RESULT["email_error"] = "service e-mail non configure (Administration → E-mails)"
        else:
            severity = {"info": "Information", "warning": "Alerte", "critical": "CRITIQUE"}.get(event.level, event.level)
            lines = [
                "Bonjour,",
                "",
                "Le bouclier de securite de LineUp a detecte une activite suspecte.",
                "",
                "Type : " + label,
                "Gravite : " + severity,
                "Date : " + when,
                "Adresse source : " + source + " (" + where + ")",
                "Appareil : " + describe_device(event.user_agent),
                "Adresse demandee : " + (event.path or "-"),
                "Detail : " + (event.detail or "-"),
                "Defense automatique : " + (event.action or "aucune"),
                "",
                "Voir l'incident et gerer les blocages : https://lineup-66lo.onrender.com/administration/securite/",
                "",
            ]
            if event.level == "critical":
                lines.append("Intervention conseillee : ouvrez la page Securite, verifiez la source puis changez votre mot de passe administrateur si l'attaque persiste.")
            else:
                lines.append("Aucune action n'est necessaire si vous reconnaissez cette activite.")
            lines += ["", "— LineUp"]
            EmailMessage(
                subject="Alerte securite LineUp : " + label,
                body="\n".join(lines),
                from_email=conf.get("from_email") or conf.get("username"),
                to=[conf.get("username")],
            ).send(fail_silently=False)
            sent = True
            LAST_ALERT_RESULT["email"] = True
    except Exception as exc:
        sent = False
        LAST_ALERT_RESULT["email"] = False
        LAST_ALERT_RESULT["email_error"] = str(exc).split("\n")[0][:200]
    created = 0
    try:
        from notifications.services import notify

        text = ("Securite : " + label + " depuis " + source)[:250]
        for admin in User.objects.filter(Q(is_staff=True) | Q(is_superuser=True)):
            if notify(admin, None, "system", text, "/administration/securite/") is not None:
                created += 1
    except Exception as exc:
        LAST_ALERT_RESULT["notif_error"] = str(exc).split("\n")[0][:200]
    LAST_ALERT_RESULT["notifications"] = created
    return sent


def alert(event, force=False):
    """Envoie l'alerte en evitant les repetitions (une par type toutes les 5 minutes)."""
    if event is None:
        return False
    key = "lu-sec-mail:" + (event.kind or "x")
    if not force:
        try:
            if cache.get(key):
                return False
            cache.set(key, 1, 300)
        except Exception:
            pass
    return send_alert(event)


def trigger(kind, level="warning", request=None, detail="", block_minutes=0, action="", username="", ip="", permanent=False, force_alert=False):
    """Signale un incident, applique la defense automatique et previent l'administrateur."""
    try:
        ensure_tables()
    except Exception:
        pass
    address = ip or (client_ip(request) if request is not None else "")
    note = action or ""
    blocked = False
    if block_minutes or permanent:
        row = block_ip(address, reason=detail, minutes=block_minutes or 60, permanent=permanent, request=request)
        if row is not None:
            blocked = True
            if row.permanent or row.blocked_until is None:
                note = "Adresse bloquee automatiquement (blocage definitif)"
            else:
                note = "Adresse bloquee automatiquement jusqu'au " + timezone.localtime(row.blocked_until).strftime("%d/%m a %H:%M")
    event = log_event(kind, level, request=request, detail=detail, action=note, blocked=blocked, username=username, ip=address)
    if event is not None and level in ("warning", "critical"):
        alert(event, force=force_alert)
    if blocked and request is not None:
        try:
            request._lu_security_blocked = True
        except Exception:
            pass
    return event
