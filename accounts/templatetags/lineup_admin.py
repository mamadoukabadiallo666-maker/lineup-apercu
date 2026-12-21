"""Indicateurs reels affiches en tete de l'administration Django de LineUp."""
from datetime import datetime, time, timedelta

from django import template
from django.db.models import Count
from django.urls import reverse
from django.utils import timezone

register = template.Library()


def _flag(code):
    code = (code or "").upper()
    if len(code) == 2 and code.isalpha():
        return "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in code)
    return "\U0001F30D"


@register.simple_tag
def lineup_admin_dashboard():
    """Compteurs et apercus pour le tableau de bord de /admin/ (comptes staff uniquement)."""
    from django.contrib.auth import get_user_model

    from ..models import DailyActivity, Profile

    User = get_user_model()
    now = timezone.now()
    today = timezone.localdate()
    start_today = timezone.make_aware(datetime.combine(today, time.min))

    users = User.objects.all()
    profiles = Profile.objects.all()

    total_users = users.count()
    new_today = users.filter(date_joined__gte=start_today).count()
    new_7d = users.filter(date_joined__gte=now - timedelta(days=7)).count()
    new_30d = users.filter(date_joined__gte=now - timedelta(days=30)).count()

    online_now = profiles.filter(last_seen__gte=now - timedelta(minutes=2)).count()
    seen_today = profiles.filter(last_seen__gte=start_today).count()
    recorded_today = DailyActivity.objects.filter(day=today).count()
    active_today = max(seen_today, recorded_today)
    active_7d = profiles.filter(last_seen__gte=now - timedelta(days=7)).count()
    active_30d = profiles.filter(last_seen__gte=now - timedelta(days=30)).count()

    total_profiles = profiles.count() or 1
    countries = []
    rows = profiles.values("country", "country_name").annotate(n=Count("id")).order_by("-n")[:5]
    for row in rows:
        code = (row["country"] or "").upper()
        name = row["country_name"] or code or "Pays non détecté"
        countries.append({
            "code": code,
            "flag": _flag(code),
            "name": name,
            "count": row["n"],
            "share": round(100 * row["n"] / total_profiles),
        })

    recent = []
    for account in users.select_related("profile").order_by("-date_joined")[:4]:
        prof = getattr(account, "profile", None)
        if prof is None:
            continue
        place = ", ".join(part for part in [prof.geo_city, prof.country_name or prof.country] if part)
        recent.append({
            "url": reverse("profile", args=[account.username]),
            "name": prof.name,
            "flag": _flag(prof.country),
            "place": place or "Lieu non détecté",
            "joined": account.date_joined,
            "online": prof.is_online,
        })

    return {
        "generated": now,
        "total_users": total_users,
        "online_now": online_now,
        "new_today": new_today,
        "new_7d": new_7d,
        "new_30d": new_30d,
        "active_today": active_today,
        "active_7d": active_7d,
        "active_30d": active_30d,
        "countries": countries,
        "recent": recent,
    }

@register.simple_tag
def days_peak(days):
    """Plus grande valeur (inscriptions ou actifs) sur la periode, pour l'axe du graphique."""
    peak = 1
    for day in days or []:
        try:
            peak = max(peak, int(day.get("new", 0) or 0), int(day.get("active", 0) or 0))
        except Exception:
            continue
    return peak


@register.simple_tag
def axis_ticks(peak, steps=4):
    """Graduations de l'axe vertical, de la valeur maximale a zero."""
    try:
        peak = int(peak)
    except Exception:
        peak = 0
    try:
        steps = max(1, int(steps))
    except Exception:
        steps = 4
    return [round(peak * (steps - i) / steps) for i in range(steps + 1)]
