from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from accounts.models import blocked_user_ids, friend_ids
from .models import LiveStream, Post

LIVE_MAX_SECONDS = 2 * 60 * 60


def friend_ids_for(user):
    return friend_ids(user)


def visible_posts_for(user):
    queryset = Post.objects.select_related("author", "author__profile", "page", "live_stream")
    if not user.is_authenticated:
        return queryset.filter(audience="public").order_by("-created_at")
    hidden = blocked_user_ids(user)
    return (
        queryset.filter(
            Q(audience="public") | Q(author=user) | Q(audience="friends", author_id__in=friend_ids_for(user))
        )
        .exclude(author_id__in=hidden)
        .order_by("-created_at")
    )


def live_limit_reached(stream, now=None):
    """Vrai quand le direct a atteint sa duree maximale (2 heures)."""
    if not stream.started_at:
        return False
    now = now or timezone.now()
    return (now - stream.started_at) >= timedelta(seconds=LIVE_MAX_SECONDS)


def enforce_live_limit(stream, now=None):
    """Termine un direct arrive a 2 heures et publie sa rediffusion."""
    if stream.status != "live" or not live_limit_reached(stream, now):
        return False
    now = now or timezone.now()
    stream.status = "ended"
    stream.ended_at = now
    stream.last_heartbeat = now
    stream.save(update_fields=["status", "ended_at", "last_heartbeat"])
    publish_live_replay(stream)
    return True


def publish_live_replay(stream):
    """Publie la rediffusion d'un direct termine comme publication du fil."""
    if stream.status != "ended":
        return None
    if Post.objects.filter(live_stream=stream).exists():
        return None
    if not stream.clips.exists():
        return None
    return Post.objects.create(
        author=stream.host,
        body=stream.title,
        audience="public",
        live_stream=stream,
    )


def finalize_stale_live_streams(now=None):
    """Termine les directs dont l'animateur n'envoie plus de segments."""
    now = now or timezone.now()
    cutoff = now - timedelta(seconds=35)
    for stream in LiveStream.objects.filter(status="live", last_heartbeat__lt=cutoff):
        stream.status = "ended"
        stream.ended_at = now
        stream.save(update_fields=["status", "ended_at"])
        publish_live_replay(stream)
    limite = now - timedelta(seconds=LIVE_MAX_SECONDS)
    for stream in LiveStream.objects.filter(status="live", started_at__isnull=False, started_at__lte=limite):
        enforce_live_limit(stream, now)


def live_streams_now(user):
    """Directs reellement en cours, visibles par cet utilisateur."""
    now = timezone.now()
    cutoff = now - timedelta(seconds=35)
    finalize_stale_live_streams(now)
    hidden = blocked_user_ids(user) if getattr(user, "is_authenticated", False) else []
    streams = list(
        LiveStream.objects.filter(status="live", last_heartbeat__gte=cutoff)
        .exclude(host_id__in=hidden)
        .select_related("host__profile")
    )
    for stream in streams:
        stream.viewer_count = stream.viewers.filter(
            last_seen__gte=now - timedelta(seconds=12)
        ).count()
    return streams
