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
            "username": account.username,
            "flag": _flag(prof.country),
            "place": place or "Lieu non détecté",
            "joined": account.date_joined,
            "online": prof.is_online,
        })

    # Serie sur 14 jours pour les graphiques du tableau de bord.
    day_start = today - timedelta(days=13)
    first_start = timezone.make_aware(datetime.combine(day_start, time.min))
    joined_by_day = {}
    for joined_at in users.filter(date_joined__gte=first_start).values_list("date_joined", flat=True):
        d = timezone.localtime(joined_at).date()
        joined_by_day[d] = joined_by_day.get(d, 0) + 1
    active_by_day = {}
    for row in DailyActivity.objects.filter(day__gte=day_start).values("day").annotate(n=Count("id")):
        active_by_day[row["day"]] = row["n"]
    days = []
    for offset in range(14):
        d = day_start + timedelta(days=offset)
        days.append({"date": d, "new": joined_by_day.get(d, 0), "active": active_by_day.get(d, 0)})
    peak = max([1] + [max(x["new"], x["active"]) for x in days])
    for x in days:
        x["new_h"] = round(100.0 * x["new"] / peak)
        x["active_h"] = round(100.0 * x["active"] / peak)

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
        "days": days,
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

def _scaled_series(days, key, width=300, height=100):
    """Points (x, y) d'une serie 0-100 pour un graphique SVG, avec une marge en haut."""
    days = list(days or [])
    n = len(days)
    if n == 0:
        return [], float(width), float(height)
    try:
        width = float(width)
        height = float(height)
    except Exception:
        width, height = 300.0, 100.0
    top = 6.0
    usable = max(height - top, 1.0)
    step = width / (n - 1) if n > 1 else 0.0
    pts = []
    for i, day in enumerate(days):
        try:
            value = float(day.get(key, 0) or 0)
        except Exception:
            value = 0.0
        value = max(0.0, min(100.0, value))
        x = round(i * step, 2)
        y = round(top + (1.0 - value / 100.0) * usable, 2)
        pts.append((x, y))
    return pts, width, height


@register.simple_tag
def series_points(days, key, width=300, height=100):
    """Liste de points 'x,y x,y' pour une polyligne SVG."""
    pts, _w, _h = _scaled_series(days, key, width, height)
    return " ".join(str(x) + "," + str(y) for x, y in pts)


@register.simple_tag
def area_path(days, key, width=300, height=100):
    """Chemin SVG ferme sous la courbe, pour un remplissage degrade."""
    pts, _w, h = _scaled_series(days, key, width, height)
    if not pts:
        return ""
    parts = ["M " + str(pts[0][0]) + "," + str(h)]
    parts += ["L " + str(x) + "," + str(y) for x, y in pts]
    parts.append("L " + str(pts[-1][0]) + "," + str(h) + " Z")
    return " ".join(parts)


@register.simple_tag
def donut_style(countries):
    """Degrade conique pour l'anneau de repartition par pays (memes couleurs que la legende)."""
    colors = ["#2fe3b0", "#5aa2ff", "#ffc453", "#ff8080", "#b48cff"]
    parts = []
    acc = 0.0
    for i, row in enumerate(countries or []):
        try:
            share = float(row.get("share", 0) or 0)
        except Exception:
            share = 0.0
        if share <= 0:
            continue
        color = colors[i] if i < len(colors) else "rgba(255,255,255,.22)"
        parts.append(color + " " + format(acc, ".1f") + "% " + format(acc + share, ".1f") + "%")
        acc += share
    if acc < 100.0:
        parts.append("rgba(255,255,255,.10) " + format(acc, ".1f") + "% 100%")
    if not parts:
        return "conic-gradient(rgba(255,255,255,.12) 0 100%)"
    return "conic-gradient(" + ", ".join(parts) + ")"

@register.simple_tag
def period_change(days, key="new", span=7):
    """Evolution en pourcentage entre la periode recente et la precedente."""
    days = list(days or [])
    try:
        span = max(1, int(span))
    except Exception:
        span = 7

    def total(rows):
        value = 0.0
        for row in rows:
            try:
                value += float(row.get(key, 0) or 0)
            except Exception:
                continue
        return value

    current = total(days[-span:])
    previous = total(days[-(span * 2):-span])
    if previous > 0:
        pct = round((current - previous) * 100.0 / previous)
    else:
        pct = 100 if current > 0 else 0
    return {
        "pct": abs(pct),
        "up": pct >= 0,
        "cur": current,
        "prev": previous,
        "has_prev": previous > 0,
    }
