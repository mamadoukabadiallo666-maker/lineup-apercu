import os
import hashlib
import hmac
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView, PasswordResetView
from django.core.cache import cache
from django.contrib.auth.models import User
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from notifications.services import notify

from .forms import AccountForm, ProfileForm, SignUpForm
from .models import (
    Block,
    Follow,
    Friendship,
    Profile,
    Report,
    are_friends,
    blocked_user_ids,
    friendship_between,
    is_blocked_between,
)


def _safe_next(request, fallback):
    target = request.POST.get("next") or ""
    if target and url_has_allowed_host_and_scheme(
        target, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(target)
    return redirect(fallback)


class ThrottledLoginView(LoginView):
    template_name = "accounts/login.html"
    MAX_ATTEMPTS = 8
    LOCK_SECONDS = 900

    def _key(self):
        username = (self.request.POST.get("username") or "").strip().lower()[:150]
        if username:
            return f"lu-login-fail:user:{username}"
        ip = self.request.META.get("REMOTE_ADDR", "")[:64]
        return f"lu-login-fail:ip:{ip}"

    def post(self, request, *args, **kwargs):
        if cache.get(self._key(), 0) >= self.MAX_ATTEMPTS:
            try:
                from .security import client_ip, trigger

                ip = client_ip(request)
                username = (request.POST.get("username") or "").strip()[:150]
                if ip and not cache.get("lu-sec-loginlock:" + ip):
                    cache.set("lu-sec-loginlock:" + ip, 1, 900)
                    trigger(
                        "brute_force",
                        "critical",
                        request=request,
                        detail="Compte « " + (username or "inconnu") + " : plus de 8 mots de passe essayes en 15 minutes",
                        block_minutes=1440,
                        username=username,
                        ip=ip,
                    )
            except Exception:
                pass
            form = self.get_form()
            form.add_error(None, "Trop de tentatives. Réessayez dans 15 minutes.")
            return self.render_to_response(self.get_context_data(form=form))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        cache.delete(self._key())
        response = super().form_valid(form)
        user = self.request.user
        try:
            if user.is_staff or user.is_superuser:
                from .models import SecurityEvent
                from .security import client_ip, log_event, trigger

                ip = client_ip(self.request)
                seen = SecurityEvent.objects.filter(kind="admin_login", ip=ip).exists()
                if not seen:
                    trigger(
                        "admin_login",
                        "warning",
                        request=self.request,
                        detail="Connexion a l'administration depuis une nouvelle adresse (" + ip + ")",
                        username=user.username,
                        ip=ip,
                    )
                else:
                    log_event(
                        "admin_login",
                        "info",
                        request=self.request,
                        detail="Connexion administrateur",
                        username=user.username,
                        ip=ip,
                    )
        except Exception:
            pass
        if user.is_staff or user.is_superuser:
            # Un administrateur doit toujours franchir l'étape du code à 6 chiffres.
            self.request.session["lu_2fa_ok"] = False
            target = self.request.POST.get("next") or self.request.GET.get("next") or ""
            if target:
                self.request.session["lu_2fa_next"] = target
            try:
                enabled = bool(user.profile.totp_enabled and user.profile.totp_secret)
            except Exception:
                enabled = False
            return redirect("two_factor_verify" if enabled else "two_factor_setup")
        return response

    def form_invalid(self, form):
        key = self._key()
        try:
            cache.set(key, cache.get(key, 0) + 1, self.LOCK_SECONDS)
        except Exception:
            pass
        try:
            from config.middleware import _security_counter
            from .security import client_ip, trigger

            ip = client_ip(self.request)
            if ip:
                fails = _security_counter("lu-sec-loginip:" + ip, 900)
                if fails == 5:
                    trigger(
                        "brute_force",
                        "warning",
                        request=self.request,
                        detail="5 mots de passe incorrects essayes depuis la meme adresse en 15 minutes",
                        block_minutes=1440,
                        username=(self.request.POST.get("username") or "").strip()[:150],
                        ip=ip,
                    )
        except Exception:
            pass
        return super().form_invalid(form)


def signup(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        # Localisation de l'utilisateur (fuseau du téléphone ou adresse IP) pour les statistiques.
        try:
            from config.geo import geo_from_request

            code, name, city, lat, lon = geo_from_request(request)
            if code:
                Profile.objects.filter(user=user).update(
                    country=code, country_name=name, geo_city=city, geo_lat=lat, geo_lon=lon
                )
        except Exception:
            pass
        try:
            from .models import DailyActivity

            DailyActivity.objects.get_or_create(user=user, day=timezone.localdate())
        except Exception:
            pass
        login(request, user)
        messages.success(request, "Bienvenue sur LineUp.")
        return redirect("inbox")
    return render(request, "accounts/signup.html", {"form": form})


@login_required
def profile(request, username):
    account = get_object_or_404(
        User.objects.select_related("profile"), username=username
    )
    from feed.services import visible_posts_for

    posts = visible_posts_for(request.user).filter(author=account).prefetch_related(
        "reactions",
        "share_records",
        "comments__author__profile",
        "comments__replies__author__profile",
    )
    from feed.views import _decorate as decorate_posts
    if request.user.is_authenticated and request.user != account:
        link = friendship_between(request.user, account)
        if link is None:
            friend_state = "none"
        elif link.status == Friendship.ACCEPTED:
            friend_state = "friends"
        elif link.requester_id == request.user.pk:
            friend_state = "sent"
        else:
            friend_state = "received"
        pending_id = link.pk if friend_state == "received" else 0
    else:
        friend_state = "self" if request.user == account else "anon"
        pending_id = 0
    blocked_by_me = bool(
        request.user.is_authenticated
        and Block.objects.filter(blocker=request.user, blocked=account).exists()
    )
    blocked_by_target = bool(
        request.user.is_authenticated
        and Block.objects.filter(blocker=account, blocked=request.user).exists()
    )
    from feed.models import Reel

    tab = request.GET.get("tab", "publications")
    if tab not in ("publications", "photos", "videos", "amis", "apropos"):
        tab = "publications"
    photo_posts = posts.exclude(image="").exclude(image__isnull=True)
    video_posts = posts.filter((Q(video__isnull=False) & ~Q(video="")) | Q(live_stream__isnull=False))
    reels = Reel.objects.filter(author=account).order_by("-created_at")
    friends_list = account.profile.friends().order_by("profile__display_name", "username")
    context = {
        "account": account,
        "account_profile": account.profile,
        "posts": decorate_posts(list(posts), request.user),
        "tab": tab,
        "photo_posts": photo_posts,
        "video_posts": video_posts,
        "reels": reels,
        "friends_list": friends_list,
        "photos_count": photo_posts.count(),
        "videos_count": video_posts.count() + reels.count(),
        "reels_count": reels.count(),
        "last_post": posts.first(),
        "blocked_by_me": blocked_by_me,
        "blocked_by_target": blocked_by_target,
        "posts_count": posts.count(),
        "followers_count": account.followers.count(),
        "following_count": account.following.count(),
        "friend_count": account.profile.friends().count(),
        "is_me": request.user == account,
        "am_i_following": request.user.is_authenticated
        and Follow.objects.filter(follower=request.user, following=account).exists(),
        "are_friends": are_friends(request.user, account),
        "friend_state": friend_state,
        "pending_id": pending_id,
    }
    return render(request, "accounts/profile.html", context)


@login_required
@require_POST
def toggle_follow(request, username):
    target = get_object_or_404(User, username=username)
    if target == request.user:
        return redirect("profile", username=username)
    if is_blocked_between(request.user, target):
        messages.error(request, "Impossible : l'un de vous a bloqué l'autre.")
        return redirect("profile", username=username)
    follow, created = Follow.objects.get_or_create(
        follower=request.user, following=target
    )
    if not created:
        follow.delete()
    else:
        notify(
            target,
            request.user,
            "follow",
            f"{request.user.profile.name} a commencé à vous suivre.",
            reverse("profile", args=[request.user.username]),
        )
    return _safe_next(request, reverse("profile", args=[username]))


@login_required
@require_POST
def send_friend_request(request, username):
    target = get_object_or_404(User, username=username)
    if target == request.user:
        return redirect("profile", username=username)
    if is_blocked_between(request.user, target):
        messages.error(request, "Impossible d'envoyer une demande : l'un de vous a bloqué l'autre.")
        return redirect("profile", username=username)
    link = friendship_between(request.user, target)
    if link is None:
        Friendship.objects.create(requester=request.user, addressee=target)
        notify(
            target,
            request.user,
            "friend",
            f"{request.user.profile.name} vous a envoyé une demande d'ami.",
            reverse("friend_requests"),
        )
        messages.success(request, f"Demande d'ami envoyée à {target.profile.name}.")
    elif link.status == Friendship.ACCEPTED:
        messages.info(request, "Vous êtes déjà amis.")
    elif link.requester_id == request.user.pk:
        messages.info(request, "Votre demande d'ami est déjà en attente.")
    else:
        link.accept()
        notify(
            target,
            request.user,
            "friend",
            f"{request.user.profile.name} a accepté votre demande d'ami.",
            reverse("profile", args=[request.user.username]),
        )
        messages.success(request, f"Vous êtes maintenant amis avec {target.profile.name}.")
    return _safe_next(request, reverse("profile", args=[username]))


@login_required
def friend_requests(request):
    received = Friendship.objects.filter(
        addressee=request.user, status=Friendship.PENDING
    ).select_related("requester", "requester__profile")
    sent = Friendship.objects.filter(
        requester=request.user, status=Friendship.PENDING
    ).select_related("addressee", "addressee__profile")
    friends = request.user.profile.friends()
    return render(
        request,
        "accounts/friend_requests.html",
        {"received": received, "sent": sent, "friends": friends},
    )


@login_required
@require_POST
def accept_friend_request(request, pk):
    link = get_object_or_404(
        Friendship, pk=pk, addressee=request.user, status=Friendship.PENDING
    )
    link.accept()
    notify(
        link.requester,
        request.user,
        "friend",
        f"{request.user.profile.name} a accepté votre demande d'ami.",
        reverse("profile", args=[request.user.username]),
    )
    messages.success(
        request, f"Vous êtes maintenant amis avec {link.requester.profile.name}."
    )
    return _safe_next(request, reverse("friend_requests"))


@login_required
@require_POST
def decline_friend_request(request, pk):
    link = get_object_or_404(
        Friendship, pk=pk, addressee=request.user, status=Friendship.PENDING
    )
    name = link.requester.profile.name
    link.delete()
    messages.info(request, f"Demande de {name} refusée.")
    return redirect(reverse("friend_requests"))


@login_required
@require_POST
def remove_friend(request, username):
    target = get_object_or_404(User, username=username)
    link = friendship_between(request.user, target)
    if link is not None:
        link.delete()
    messages.info(request, f"Vous avez retiré {target.profile.name} de vos amis.")
    return _safe_next(request, reverse("profile", args=[username]))


@login_required
def settings_hub(request):
    return render(request, "accounts/settings.html")

@login_required
def profile_dashboard(request):
    """Tableau de bord du profil : audience, contenus et engagement réels."""
    from datetime import timedelta

    from django.db.models import Count, F
    from django.db.models.functions import TruncDate

    from feed.models import Comment, Post, Reaction, Reel, SavedPost, Share
    from stories.models import Story, StoryReaction, StoryView

    user = request.user
    profile = user.profile
    now = timezone.now()
    cutoff = now - timedelta(days=30)

    posts = Post.objects.filter(author=user)
    posts_count = posts.count()
    photos_count = posts.exclude(image="").exclude(image__isnull=True).count()
    videos_count = posts.filter((Q(video__isnull=False) & ~Q(video="")) | Q(live_stream__isnull=False)).count()
    audio_count = posts.exclude(audio="").exclude(audio__isnull=True).count()
    reels_count = Reel.objects.filter(author=user).count()

    reactions_received = Reaction.objects.filter(post__author=user)
    comments_received = Comment.objects.filter(post__author=user)
    shares_received = Share.objects.filter(post__author=user)
    saves_received = SavedPost.objects.filter(post__author=user)

    reactions_count = reactions_received.count()
    comments_count = comments_received.count()
    shares_count = shares_received.count()
    saves_count = saves_received.count()
    interactions_count = reactions_count + comments_count + shares_count

    recent_posts_count = posts.filter(created_at__gte=cutoff).count()
    recent_reactions_count = reactions_received.filter(created_at__gte=cutoff).count()
    recent_comments_count = comments_received.filter(created_at__gte=cutoff).count()
    recent_shares_count = shares_received.filter(created_at__gte=cutoff).count()
    recent_interactions_count = (
        recent_reactions_count + recent_comments_count + recent_shares_count
    )

    friends_count = profile.friends().count()
    followers_count = user.followers.count()
    following_count = user.following.count()
    new_followers_count = Follow.objects.filter(
        following=user, created_at__gte=cutoff
    ).count()
    pending_received = Friendship.objects.filter(
        addressee=user, status=Friendship.PENDING
    ).count()
    pending_sent = Friendship.objects.filter(
        requester=user, status=Friendship.PENDING
    ).count()

    stories = Story.objects.filter(author=user)
    stories_count = stories.count()
    active_stories_count = stories.filter(expires_at__gt=now).count()
    story_views_count = StoryView.objects.filter(story__author=user).count()
    story_reactions_count = StoryReaction.objects.filter(story__author=user).count()

    top_posts = list(
        posts.annotate(
            nb_reactions=Count("reactions", distinct=True),
            nb_comments=Count("comments", distinct=True),
            nb_shares=Count("share_records", distinct=True),
        )
        .annotate(engagement=F("nb_reactions") + F("nb_comments") + F("nb_shares"))
        .order_by("-engagement", "-created_at")[:5]
    )

    today = timezone.localtime(now).date()
    week_start = today - timedelta(days=6)

    def counts_by_day(queryset):
        rows = (
            queryset.filter(created_at__date__gte=week_start)
            .annotate(day=TruncDate("created_at"))
            .values("day")
            .annotate(total=Count("id"))
        )
        return {row["day"]: row["total"] for row in rows}

    posts_by_day = counts_by_day(posts)
    reactions_by_day = counts_by_day(reactions_received)
    comments_by_day = counts_by_day(comments_received)
    shares_by_day = counts_by_day(shares_received)

    day_labels = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
    activity = []
    max_value = 1
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        nb_posts = posts_by_day.get(day, 0)
        nb_interactions = (
            reactions_by_day.get(day, 0)
            + comments_by_day.get(day, 0)
            + shares_by_day.get(day, 0)
        )
        max_value = max(max_value, nb_posts, nb_interactions)
        activity.append(
            {
                "date": day,
                "label": day_labels[day.weekday()],
                "day_number": day.day,
                "posts": nb_posts,
                "interactions": nb_interactions,
            }
        )
    for row in activity:
        row["post_pct"] = (
            max(4, round(row["posts"] * 100 / max_value)) if row["posts"] else 0
        )
        row["inter_pct"] = (
            max(4, round(row["interactions"] * 100 / max_value))
            if row["interactions"]
            else 0
        )
    week_total = sum(row["posts"] + row["interactions"] for row in activity)

    recent_followers = list(
        Follow.objects.filter(following=user)
        .select_related("follower", "follower__profile")
        .order_by("-created_at")[:5]
    )

    profile_fields = [
        ("Photo de profil", bool(profile.avatar)),
        ("Photo de couverture", bool(profile.cover)),
        ("Bio", bool(profile.bio)),
        ("Ville", bool(profile.city)),
        ("Site web", bool(profile.website)),
    ]
    profile_done = sum(1 for _, done in profile_fields if done)
    profile_completion = round(profile_done * 100 / len(profile_fields))

    context = {
        "dashboard_profile": profile,
        "posts_count": posts_count,
        "photos_count": photos_count,
        "videos_count": videos_count,
        "audio_count": audio_count,
        "reels_count": reels_count,
        "reactions_count": reactions_count,
        "comments_count": comments_count,
        "shares_count": shares_count,
        "saves_count": saves_count,
        "interactions_count": interactions_count,
        "recent_posts_count": recent_posts_count,
        "recent_interactions_count": recent_interactions_count,
        "recent_reactions_count": recent_reactions_count,
        "recent_comments_count": recent_comments_count,
        "recent_shares_count": recent_shares_count,
        "friends_count": friends_count,
        "followers_count": followers_count,
        "following_count": following_count,
        "new_followers_count": new_followers_count,
        "pending_received": pending_received,
        "pending_sent": pending_sent,
        "stories_count": stories_count,
        "active_stories_count": active_stories_count,
        "story_views_count": story_views_count,
        "story_reactions_count": story_reactions_count,
        "top_posts": top_posts,
        "activity": activity,
        "week_total": week_total,
        "recent_followers": recent_followers,
        "profile_fields": profile_fields,
        "profile_completion": profile_completion,
    }
    try:
        from feed.createurs import ma_situation

        context["createurs"] = ma_situation(user)
    except Exception:
        context["createurs"] = None
    return render(request, "accounts/profile_dashboard.html", context)


@login_required
def profile_dashboard_section(request, section):
    """Détails réels derrière chaque statistique et chaque élément du tableau de bord."""
    from datetime import datetime, timedelta
    from django.db.models import Count
    from django.http import Http404
    from feed.models import Comment, Post, Reaction, Reel, SavedPost, Share
    from stories.models import Story, StoryReaction, StoryView

    user = request.user
    now = timezone.now()
    cutoff = now - timedelta(days=30)
    today = timezone.localtime(now).date()

    def person_row(person, subtitle="", meta="", action_url="", action_label="", badge=""):
        profile = getattr(person, "profile", None)
        return {
            "avatar_url": profile.avatar.url if profile and profile.avatar else "",
            "initials": profile.initials if profile else (person.username[:2].upper() if person else ""),
            "icon": "",
            "title": profile.name if profile else (person.username if person else ""),
            "subtitle": subtitle,
            "meta": meta,
            "url": reverse("profile", args=[person.username]) if person else "",
            "action_url": action_url,
            "action_label": action_label,
            "badge": badge,
            "when": None,
        }

    def post_row(post, title=None, subtitle="", meta="", icon=None, badge=""):
        if icon is None:
            if post.video:
                icon = "i-video"
            elif post.audio:
                icon = "i-mic"
            elif post.image:
                icon = ""
            else:
                icon = "i-pencil"
        if title is None:
            if post.body:
                title = post.body[:140]
            elif post.image:
                title = "Photo publiée"
            elif post.video:
                title = "Vidéo publiée"
            elif post.audio:
                title = "Note vocale publiée"
            else:
                title = "Publication"
        return {
            "avatar_url": post.image.url if post.image else "",
            "initials": "",
            "icon": icon or "",
            "title": title,
            "subtitle": subtitle,
            "meta": meta,
            "url": post.get_absolute_url(),
            "action_url": "",
            "action_label": "",
            "badge": badge,
            "when": post.created_at,
        }

    def story_row(story):
        kind_label = story.get_kind_display().lower()
        is_active = bool(story.expires_at and story.expires_at > now)
        if story.kind == "video":
            icon = "i-video"
        elif story.kind == "photo":
            icon = "i-image"
        else:
            icon = "i-pencil"
        preview = story.text[:120] if story.text else "Statut " + kind_label
        views_total = story.story_views.count()
        return {
            "avatar_url": "",
            "initials": "",
            "icon": icon,
            "title": preview,
            "subtitle": "Statut " + kind_label,
            "meta": str(views_total) + " vue" + ("s" if views_total > 1 else ""),
            "url": story.get_absolute_url(),
            "action_url": "",
            "action_label": "",
            "badge": "Actif" if is_active else "Expiré",
            "when": story.created_at,
        }

    title = "Tableau de bord"
    subtitle = ""
    rows = []
    is_activity = False
    activity_day = ""
    activity_day_iso = ""
    activity_type = ""

    if section == "publications":
        title = "Vos publications"
        subtitle = "Toutes vos publications, de la plus récente à la plus ancienne."
        posts = list(
            Post.objects.filter(author=user)
            .annotate(
                nb_reactions=Count("reactions", distinct=True),
                nb_comments=Count("comments", distinct=True),
                nb_shares=Count("share_records", distinct=True),
            )
            .order_by("-created_at")[:300]
        )
        for post in posts:
            rows.append(
                post_row(
                    post,
                    meta=str(post.nb_reactions) + " réaction(s) · " + str(post.nb_comments) + " commentaire(s) · " + str(post.nb_shares) + " partage(s)",
                )
            )
    elif section == "amis":
        title = "Vos amis"
        subtitle = "Les personnes avec qui vous êtes ami sur LineUp."
        for person in user.profile.friends().order_by("username"):
            rows.append(
                person_row(
                    person,
                    subtitle="Ami",
                    action_url=reverse("start_private", args=[person.username]),
                    action_label="Message",
                )
            )
    elif section == "abonnes":
        title = "Vos abonnés"
        subtitle = "Les personnes qui suivent votre profil."
        for follow in Follow.objects.filter(following=user).select_related("follower__profile").order_by("-created_at"):
            row = person_row(follow.follower, subtitle="Vous suit", meta="@" + follow.follower.username)
            row["when"] = follow.created_at
            rows.append(row)
    elif section == "nouveaux-abonnes":
        title = "Nouveaux abonnés"
        subtitle = "Les personnes qui vous ont suivi ces 30 derniers jours."
        for follow in Follow.objects.filter(following=user, created_at__gte=cutoff).select_related("follower__profile").order_by("-created_at"):
            row = person_row(follow.follower, subtitle="Nouvel abonné", meta="@" + follow.follower.username)
            row["when"] = follow.created_at
            rows.append(row)
    elif section == "abonnements":
        title = "Vos abonnements"
        subtitle = "Les profils que vous suivez."
        for follow in Follow.objects.filter(follower=user).select_related("following__profile").order_by("-created_at"):
            row = person_row(follow.following, subtitle="Vous êtes abonné", meta="@" + follow.following.username)
            row["when"] = follow.created_at
            rows.append(row)
    elif section == "reactions":
        title = "Réactions reçues"
        subtitle = "Les personnes qui ont réagi à vos publications."
        items = Reaction.objects.filter(post__author=user).select_related("user__profile", "post").order_by("-created_at")[:300]
        for item in items:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(
                item.user,
                subtitle="a réagi avec " + item.get_kind_display() + " à votre publication",
                meta=excerpt,
                action_url=item.post.get_absolute_url(),
                action_label="Voir",
                badge=item.get_kind_display(),
            )
            row["when"] = item.created_at
            rows.append(row)
    elif section == "commentaires":
        title = "Commentaires reçus"
        subtitle = "Les commentaires laissés sur vos publications."
        items = Comment.objects.filter(post__author=user).select_related("author__profile", "post").order_by("-created_at")[:300]
        for item in items:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(
                item.author,
                subtitle="a commenté : " + item.body[:140],
                meta=excerpt,
                action_url=item.post.get_absolute_url(),
                action_label="Voir",
            )
            row["when"] = item.created_at
            rows.append(row)
    elif section == "partages":
        title = "Partages"
        subtitle = "Les partages de vos publications."
        items = Share.objects.filter(post__author=user).select_related("user__profile", "post").order_by("-created_at")[:300]
        for item in items:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(
                item.user,
                subtitle="a partagé votre publication · " + item.get_channel_display(),
                meta=excerpt,
                action_url=item.post.get_absolute_url(),
                action_label="Voir",
            )
            row["when"] = item.created_at
            rows.append(row)
    elif section == "enregistrements":
        title = "Enregistrements"
        subtitle = "Les personnes qui ont enregistré vos publications."
        items = SavedPost.objects.filter(post__author=user).select_related("user__profile", "post").order_by("-created_at")[:300]
        for item in items:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(
                item.user,
                subtitle="a enregistré votre publication",
                meta=excerpt,
                action_url=item.post.get_absolute_url(),
                action_label="Voir",
            )
            row["when"] = item.created_at
            rows.append(row)
    elif section == "vues-statuts":
        title = "Vues de vos statuts"
        subtitle = "Les personnes qui ont vu vos statuts."
        items = StoryView.objects.filter(story__author=user).select_related("viewer__profile", "story").order_by("-created_at")[:300]
        for item in items:
            preview = item.story.text[:100] if item.story.text else "Votre statut"
            row = person_row(
                item.viewer,
                subtitle="a vu votre statut",
                meta=preview,
                action_url=item.story.get_absolute_url(),
                action_label="Voir",
            )
            row["when"] = item.created_at
            rows.append(row)
    elif section == "reactions-statuts":
        title = "Réactions à vos statuts"
        subtitle = "Les réactions reçues sur vos statuts."
        items = StoryReaction.objects.filter(story__author=user).select_related("user__profile", "story").order_by("-created_at")[:300]
        for item in items:
            preview = item.story.text[:100] if item.story.text else "Votre statut"
            row = person_row(
                item.user,
                subtitle="a réagi " + item.emoji + " à votre statut",
                meta=preview,
                action_url=item.story.get_absolute_url(),
                action_label="Voir",
                badge=item.emoji,
            )
            row["when"] = item.created_at
            rows.append(row)
    elif section == "interactions":
        title = "Toutes les interactions"
        subtitle = "Réactions, commentaires et partages reçus sur vos publications."
        combined = []
        for item in Reaction.objects.filter(post__author=user).select_related("user__profile", "post").order_by("-created_at")[:200]:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(item.user, subtitle="a réagi avec " + item.get_kind_display(), meta=excerpt, action_url=item.post.get_absolute_url(), action_label="Voir", badge=item.get_kind_display())
            row["when"] = item.created_at
            combined.append((item.created_at, row))
        for item in Comment.objects.filter(post__author=user).select_related("author__profile", "post").order_by("-created_at")[:200]:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(item.author, subtitle="a commenté : " + item.body[:140], meta=excerpt, action_url=item.post.get_absolute_url(), action_label="Voir")
            row["when"] = item.created_at
            combined.append((item.created_at, row))
        for item in Share.objects.filter(post__author=user).select_related("user__profile", "post").order_by("-created_at")[:200]:
            excerpt = item.post.body[:100] if item.post.body else "Votre publication"
            row = person_row(item.user, subtitle="a partagé votre publication · " + item.get_channel_display(), meta=excerpt, action_url=item.post.get_absolute_url(), action_label="Voir")
            row["when"] = item.created_at
            combined.append((item.created_at, row))
        combined.sort(key=lambda pair: pair[0], reverse=True)
        rows = [pair[1] for pair in combined[:300]]
    elif section == "activite":
        title = "Détail de votre activité"
        is_activity = True
        date_param = (request.GET.get("date") or "").strip()
        activity_type = (request.GET.get("type") or "").strip()
        if activity_type not in ("posts", "interactions"):
            activity_type = ""
        day = None
        if date_param:
            try:
                day = datetime.strptime(date_param, "%Y-%m-%d").date()
            except ValueError:
                day = None
        if day:
            activity_day = day.strftime("%d/%m/%Y")
            activity_day_iso = day.isoformat()
            subtitle = "Publications et interactions reçues le " + activity_day + "."
        else:
            subtitle = "Publications et interactions reçues sur les 7 derniers jours."
        if activity_type == "posts":
            subtitle = subtitle.replace("Publications et interactions reçues", "Publications publiées")
        elif activity_type == "interactions":
            subtitle = subtitle.replace("Publications et interactions reçues", "Interactions reçues")
        start_day = today - timedelta(days=6)
        posts_qs = Post.objects.filter(author=user)
        reactions_qs = Reaction.objects.filter(post__author=user)
        comments_qs = Comment.objects.filter(post__author=user)
        shares_qs = Share.objects.filter(post__author=user)
        if day:
            posts_qs = posts_qs.filter(created_at__date=day)
            reactions_qs = reactions_qs.filter(created_at__date=day)
            comments_qs = comments_qs.filter(created_at__date=day)
            shares_qs = shares_qs.filter(created_at__date=day)
        else:
            posts_qs = posts_qs.filter(created_at__date__gte=start_day)
            reactions_qs = reactions_qs.filter(created_at__date__gte=start_day)
            comments_qs = comments_qs.filter(created_at__date__gte=start_day)
            shares_qs = shares_qs.filter(created_at__date__gte=start_day)
        combined = []
        if activity_type != "interactions":
            for post in posts_qs.order_by("-created_at")[:250]:
                excerpt = post.body[:130] if post.body else "Publication"
                row = post_row(post, title="Vous avez publié : " + excerpt, subtitle="Publication")
                combined.append((post.created_at, row))
        if activity_type != "posts":
            for item in reactions_qs.select_related("user__profile", "post").order_by("-created_at")[:250]:
                excerpt = item.post.body[:100] if item.post.body else "Votre publication"
                row = person_row(item.user, subtitle="a réagi avec " + item.get_kind_display(), meta=excerpt, action_url=item.post.get_absolute_url(), action_label="Voir", badge=item.get_kind_display())
                row["when"] = item.created_at
                combined.append((item.created_at, row))
            for item in comments_qs.select_related("author__profile", "post").order_by("-created_at")[:250]:
                excerpt = item.post.body[:100] if item.post.body else "Votre publication"
                row = person_row(item.author, subtitle="a commenté : " + item.body[:140], meta=excerpt, action_url=item.post.get_absolute_url(), action_label="Voir")
                row["when"] = item.created_at
                combined.append((item.created_at, row))
            for item in shares_qs.select_related("user__profile", "post").order_by("-created_at")[:250]:
                excerpt = item.post.body[:100] if item.post.body else "Votre publication"
                row = person_row(item.user, subtitle="a partagé votre publication · " + item.get_channel_display(), meta=excerpt, action_url=item.post.get_absolute_url(), action_label="Voir")
                row["when"] = item.created_at
                combined.append((item.created_at, row))
        combined.sort(key=lambda pair: pair[0], reverse=True)
        rows = [pair[1] for pair in combined[:350]]
    elif section == "photos":
        title = "Publications avec photo"
        subtitle = "Toutes vos photos publiées."
        for post in Post.objects.filter(author=user).exclude(image="").exclude(image__isnull=True).order_by("-created_at")[:300]:
            rows.append(post_row(post, title=post.body[:140] if post.body else "Photo publiée", subtitle="Photo"))
    elif section == "videos":
        title = "Publications avec vidéo"
        subtitle = "Toutes vos vidéos publiées."
        for post in Post.objects.filter(author=user).exclude(video="").exclude(video__isnull=True).order_by("-created_at")[:300]:
            rows.append(post_row(post, title=post.body[:140] if post.body else "Vidéo publiée", subtitle="Vidéo"))
    elif section == "audio":
        title = "Notes vocales publiées"
        subtitle = "Tous vos messages vocaux publiés."
        for post in Post.objects.filter(author=user).exclude(audio="").exclude(audio__isnull=True).order_by("-created_at")[:300]:
            rows.append(post_row(post, title=post.body[:140] if post.body else "Note vocale publiée", subtitle="Note vocale"))
    elif section == "reels":
        title = "Reels publiés"
        subtitle = "Tous vos reels."
        for reel in Reel.objects.filter(author=user).order_by("-created_at")[:300]:
            rows.append({
                "avatar_url": "",
                "initials": "",
                "icon": "i-play",
                "title": reel.caption[:140] if reel.caption else "Reel",
                "subtitle": "Reel publié",
                "meta": str(reel.likes_count) + " J’aime",
                "url": reverse("reels") + "#reel-" + str(reel.pk),
                "action_url": "",
                "action_label": "",
                "badge": "",
                "when": reel.created_at,
            })
    elif section == "statuts-actifs":
        title = "Statuts actifs"
        subtitle = "Vos statuts encore visibles."
        for story in Story.objects.filter(author=user, expires_at__gt=now).order_by("-created_at"):
            rows.append(story_row(story))
    elif section == "statuts":
        title = "Statuts publiés"
        subtitle = "Tous vos statuts, actifs et passés."
        for story in Story.objects.filter(author=user).order_by("-created_at")[:300]:
            rows.append(story_row(story))
    else:
        raise Http404("Section du tableau de bord inconnue")

    return render(
        request,
        "accounts/profile_dashboard_detail.html",
        {
            "title": title,
            "subtitle": subtitle,
            "rows": rows,
            "section": section,
            "back_url": reverse("profile_dashboard"),
            "is_activity": is_activity,
            "activity_day": activity_day,
            "activity_day_iso": activity_day_iso,
            "activity_type": activity_type,
        },
    )


@login_required
@require_POST
def appearance_settings(request):
    theme = (request.POST.get("theme") or "").strip()
    if theme not in ("dark", "light"):
        theme = "dark"
    Profile.objects.filter(user=request.user).update(theme=theme)
    from .i18n import translate

    lang = getattr(request, "lineup_language", "fr")
    messages.success(
        request,
        translate(
            lang, "Thème clair activé." if theme == "light" else "Thème sombre activé."
        ),
    )
    return redirect("settings_hub")


@login_required
@require_POST
def language_settings(request):
    language = (request.POST.get("language") or "").strip()
    from .i18n import SUPPORTED_CODES, translate

    if language not in SUPPORTED_CODES:
        messages.error(request, "Langue non prise en charge.")
        return redirect("settings_hub")
    Profile.objects.filter(user=request.user).update(language=language)
    messages.success(request, translate(language, "Langue enregistrée."))
    return redirect(reverse("settings_hub") + "#langue")


@login_required
@require_POST
def data_saver_settings(request):
    """Active ou désactive l'économie de données mobiles, comme sur Facebook."""
    value = (request.POST.get("data_saver") or "").strip().lower()
    enabled = value in ("1", "true", "on", "yes")
    Profile.objects.filter(user=request.user).update(data_saver=enabled)
    from .i18n import translate

    lang = getattr(request, "lineup_language", "fr")
    messages.success(
        request,
        translate(
            lang,
            "Économie de données activée."
            if enabled
            else "Économie de données désactivée.",
        ),
    )
    return redirect(reverse("settings_hub") + "#donnees-mobiles")


@login_required
def presence_ping(request):
    Profile.objects.filter(user=request.user).update(last_seen=timezone.now())
    # Localisation : complète le pays, la ville et les coordonnées tant qu'ils manquent
    # (y compris pour les comptes créés avant l'arrivée du globe).
    try:
        row = (
            Profile.objects.filter(user=request.user)
            .values_list("country", "geo_lat")
            .first()
        )
        if row and (not row[0] or row[1] is None):
            from config.geo import geo_from_request

            code, name, city, lat, lon = geo_from_request(request)
            if code:
                values = {"country": code, "country_name": name, "geo_city": city}
                if lat is not None and lon is not None:
                    values["geo_lat"] = lat
                    values["geo_lon"] = lon
                Profile.objects.filter(user=request.user).update(**values)
    except Exception:
        pass
    return JsonResponse({"ok": True})


@login_required
def update_location(request):
    """Reçoit la position exacte du téléphone (GPS), uniquement avec l'accord de l'utilisateur."""
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "method"}, status=405)
    import json

    lat = lon = acc = None
    try:
        body = request.body or b""
        if body[:1] in (b"{",):
            data = json.loads(body.decode("utf-8") or "{}")
            lat, lon, acc = data.get("lat"), data.get("lon"), data.get("acc")
        else:
            lat, lon, acc = request.POST.get("lat"), request.POST.get("lon"), request.POST.get("acc")
        lat = float(lat)
        lon = float(lon)
        acc = float(acc) if acc not in (None, "") else None
    except (TypeError, ValueError):
        return JsonResponse({"ok": False, "error": "coords"}, status=400)
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return JsonResponse({"ok": False, "error": "range"}, status=400)
    if acc is not None:
        acc = max(0.0, min(acc, 100000.0))
    Profile.objects.filter(user=request.user).update(
        geo_lat=lat,
        geo_lon=lon,
        geo_accuracy=acc,
        geo_source="gps",
        geo_updated=timezone.now(),
    )
    return JsonResponse({"ok": True})


@login_required
def account_settings(request):
    form = AccountForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Informations du compte mises à jour.")
        return redirect("account_settings")
    return render(request, "accounts/account_settings.html", {"form": form})


@login_required
def password_change(request):
    form = PasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        messages.success(request, "Mot de passe modifié avec succès.")
        return redirect("settings_hub")
    return render(request, "accounts/password_change.html", {"form": form})


@login_required
def edit_profile(request):
    form = ProfileForm(request.POST or None, request.FILES or None, instance=request.user.profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profil mis à jour.")
        return redirect("profile", username=request.user.username)
    return render(request, "accounts/edit_profile.html", {"form": form})


@login_required
def people(request):
    from collections import Counter

    from .models import friend_ids

    query = (request.GET.get("q") or "").strip()
    friends = set(friend_ids(request.user))
    sent = set(
        Friendship.objects.filter(requester=request.user, status=Friendship.PENDING)
        .values_list("addressee_id", flat=True)
    )
    received = {
        link.requester_id: link.pk
        for link in Friendship.objects.filter(
            addressee=request.user, status=Friendship.PENDING
        )
    }
    hidden = blocked_user_ids(request.user)
    base = (
        User.objects.exclude(pk=request.user.pk)
        .exclude(pk__in=hidden)
        .select_related("profile")
    )
    mutual = Counter()
    if query:
        others = list(
            base.filter(
                Q(username__icontains=query)
                | Q(profile__display_name__icontains=query)
                | Q(profile__city__icontains=query)
            )
            .annotate(nb_followers=Count("followers"))
            .order_by("-nb_followers")[:60]
        )
    else:
        friend_list = list(friends)
        if friend_list:
            links = (
                Friendship.objects.filter(status=Friendship.ACCEPTED)
                .filter(Q(requester_id__in=friend_list) | Q(addressee_id__in=friend_list))
                .values_list("requester_id", "addressee_id")
            )
            for requester_id, addressee_id in links:
                if requester_id in friends:
                    candidate_id = addressee_id
                else:
                    candidate_id = requester_id
                if (
                    candidate_id != request.user.pk
                    and candidate_id not in friends
                    and candidate_id not in hidden
                ):
                    mutual[candidate_id] += 1
        others = list(
            base.exclude(pk__in=friends)
            .annotate(nb_followers=Count("followers"))
            .order_by("-nb_followers")[:80]
        )
        others.sort(
            key=lambda person: (
                -mutual.get(person.pk, 0),
                -person.nb_followers,
                person.username,
            )
        )
        others = others[:40]
    items = []
    for person in others:
        if person.pk in friends:
            state = "friends"
        elif person.pk in sent:
            state = "sent"
        elif person.pk in received:
            state = "received"
        else:
            state = "none"
        items.append(
            {
                "person": person,
                "state": state,
                "pending_id": received.get(person.pk, 0),
                "mutual": mutual.get(person.pk, 0),
            }
        )
    return render(
        request,
        "accounts/people.html",
        {"items": items, "pending_count": len(received), "query": query},
    )

@login_required
@require_POST
def toggle_block(request, username):
    target = get_object_or_404(User.objects.select_related("profile"), username=username)
    if target == request.user:
        return redirect("profile", username=username)
    block = Block.objects.filter(blocker=request.user, blocked=target).first()
    if block:
        block.delete()
        messages.info(request, f"Vous avez débloqué {target.profile.name}.")
    else:
        Block.objects.create(blocker=request.user, blocked=target)
        Friendship.objects.filter(
            Q(requester=request.user, addressee=target)
            | Q(requester=target, addressee=request.user)
        ).delete()
        Follow.objects.filter(
            Q(follower=request.user, following=target)
            | Q(follower=target, following=request.user)
        ).delete()
        messages.success(
            request,
            f"Vous avez bloqué {target.profile.name}. Cette personne ne peut plus vous écrire ni voir vos publications.",
        )
    return _safe_next(request, reverse("profile", args=[username]))


@login_required
def report_user(request, username):
    target = get_object_or_404(User.objects.select_related("profile"), username=username)
    if target == request.user:
        return redirect("profile", username=username)
    if request.method == "POST":
        reason = (request.POST.get("reason") or "autre").strip()
        valid = {choice[0] for choice in Report.REASON_CHOICES}
        if reason not in valid:
            reason = "autre"
        details = (request.POST.get("details") or "").strip()[:1000]
        Report.objects.create(
            reporter=request.user, target=target, reason=reason, details=details
        )
        messages.success(request, "Merci. Votre signalement a été envoyé à l'administration.")
        return redirect("profile", username=target.username)
    return render(
        request,
        "accounts/report_user.html",
        {"target_user": target, "reasons": Report.REASON_CHOICES},
    )


@login_required
def blocked_users(request):
    blocks = Block.objects.filter(blocker=request.user).select_related("blocked", "blocked__profile")
    return render(request, "accounts/blocked_users.html", {"blocks": blocks})


ADMIN_SETUP_HASH = "afde5b7b68ed803f067fed05d0dc8a186821231a54505c3ad542752fd9dd39d5"


def creator_setup(request, token):
    digest = hashlib.sha256((token or "").encode("utf-8")).hexdigest()
    if not hmac.compare_digest(digest, ADMIN_SETUP_HASH):
        raise Http404("Lien invalide.")
    already = User.objects.filter(is_superuser=True).exists()
    if already:
        raise Http404("Configuration terminée.")
    if request.method == "POST":
        if request.user.is_authenticated and request.POST.get("action") == "promote":
            request.user.is_staff = True
            request.user.is_superuser = True
            request.user.save(update_fields=["is_staff", "is_superuser"])
            messages.success(request, "Votre compte est maintenant administrateur.")
            return redirect("/admin/")
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            user.is_staff = True
            user.is_superuser = True
            user.save(update_fields=["is_staff", "is_superuser"])
            login(request, user)
            messages.success(request, "Compte administrateur créé.")
            return redirect("/admin/")
    else:
        form = SignUpForm()
    return render(request, "accounts/creator_setup.html", {"form": form, "already": already})


# ---------------------------------------------------------------------------
# Tableau de bord administrateur (réservé aux comptes staff / superutilisateurs)
# ---------------------------------------------------------------------------


def _flag_emoji(code):
    code = (code or "").upper()
    if len(code) == 2 and code.isalpha():
        return "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in code)
    return "🌍"


def _start_of_day(day):
    from datetime import datetime, time

    return timezone.make_aware(datetime.combine(day, time.min))


@login_required
def admin_guide(request):
    """Administration → Guide du développeur (réservé à l'administrateur)."""
    _staff_only(request)
    return render(request, "accounts/admin_guide.html")


@login_required
def admin_stats(request):
    """Statistiques globales de LineUp : uniquement pour l'administrateur."""
    if not (request.user.is_staff or request.user.is_superuser):
        raise Http404
    from datetime import timedelta

    from config.geo import COUNTRY_NAMES

    from .models import DailyActivity

    now = timezone.now()
    today = timezone.localdate()
    start_today = _start_of_day(today)

    users = User.objects.all()
    profiles = Profile.objects.all()

    total_users = users.count()
    new_today = users.filter(date_joined__gte=start_today).count()
    new_7d = users.filter(date_joined__gte=now - timedelta(days=7)).count()
    new_30d = users.filter(date_joined__gte=now - timedelta(days=30)).count()

    online_now = profiles.filter(last_seen__gte=now - timedelta(minutes=2)).count()
    seen_today = profiles.filter(last_seen__gte=start_today).count()
    active_7d = profiles.filter(last_seen__gte=now - timedelta(days=7)).count()
    active_30d = profiles.filter(last_seen__gte=now - timedelta(days=30)).count()
    recorded_today = DailyActivity.objects.filter(day=today).count()
    active_today = max(seen_today, recorded_today)

    # Répartition des inscrits par pays
    total_profiles = profiles.count() or 1
    raw = profiles.values("country", "country_name").annotate(n=Count("id")).order_by("-n")
    countries = []
    unknown = 0
    for row in raw:
        code = (row["country"] or "").upper()
        if not code:
            unknown += row["n"]
            continue
        name = row["country_name"] or COUNTRY_NAMES.get(code) or code
        countries.append({
            "code": code,
            "name": name,
            "flag": _flag_emoji(code),
            "count": row["n"],
            "share": round(100 * row["n"] / total_profiles),
        })
    if unknown:
        countries.append({
            "code": "",
            "name": "Pays non détecté",
            "flag": "🌍",
            "count": unknown,
            "share": round(100 * unknown / total_profiles),
        })

    # Actifs des 30 derniers jours par pays
    active_rows = (
        profiles.filter(last_seen__gte=now - timedelta(days=30))
        .values("country", "country_name")
        .annotate(n=Count("id"))
        .order_by("-n")[:8]
    )
    active_countries = []
    for row in active_rows:
        code = (row["country"] or "").upper()
        active_countries.append({
            "code": code,
            "flag": _flag_emoji(code),
            "name": row["country_name"] or COUNTRY_NAMES.get(code) or "Pays non détecté",
            "count": row["n"],
        })

    # 14 derniers jours : nouvelles inscriptions et actifs
    start_day = today - timedelta(days=13)
    new_by_day = {}
    joined_values = users.filter(date_joined__gte=_start_of_day(start_day)).values_list(
        "date_joined", flat=True
    )
    for joined in joined_values:
        day = timezone.localtime(joined).date() if timezone.is_aware(joined) else joined.date()
        new_by_day[day] = new_by_day.get(day, 0) + 1
    act_by_day = {
        row["day"]: row["n"]
        for row in DailyActivity.objects.filter(day__gte=start_day)
        .values("day")
        .annotate(n=Count("user_id"))
    }
    days = []
    for i in range(13, -1, -1):
        day = today - timedelta(days=i)
        days.append({"date": day, "new": new_by_day.get(day, 0), "active": act_by_day.get(day, 0)})
    peak = max([1] + [max(d["new"], d["active"]) for d in days])
    for d in days:
        d["new_h"] = round(100 * d["new"] / peak)
        d["active_h"] = round(100 * d["active"] / peak)

    # Derniers inscrits
    recent = []
    for account in users.select_related("profile").order_by("-date_joined")[:8]:
        try:
            prof = account.profile
        except Exception:
            prof = None
        code = (prof.country if prof else "") or ""
        recent.append({
            "url": reverse("profile", args=[account.username]),
            "name": prof.name if prof else account.username,
            "username": account.username,
            "flag": _flag_emoji(code),
            "country": (
                ((prof.geo_city + ", ") if prof and prof.geo_city else "")
                + ((prof.country_name if prof and prof.country_name else "") or COUNTRY_NAMES.get(code) or "Pays non détecté")
            ),
            "joined": account.date_joined,
            "online": bool(prof and prof.is_online),
        })

    context = {
        "total_users": total_users,
        "new_today": new_today,
        "new_7d": new_7d,
        "new_30d": new_30d,
        "online_now": online_now,
        "active_today": active_today,
        "active_7d": active_7d,
        "active_30d": active_30d,
        "countries": countries,
        "countries_found": len([c for c in countries if c["code"]]),
        "active_countries": active_countries,
        "days": days,
        "recent": recent,
        "today": today,
        "generated_at": now,
    }
    return render(request, "accounts/admin_stats.html", context)


def _staff_only(request):
    """Bloque tout le monde sauf l'administrateur."""
    if not (request.user.is_staff or request.user.is_superuser):
        raise Http404


def _people_rows(qs, limit=300):
    """Transforme des profils en lignes prêtes à afficher (nom, pays, lien vers le profil)."""
    from config.geo import COUNTRY_NAMES

    rows = []
    for prof in qs.select_related("user")[:limit]:
        code = (prof.country or "").upper()
        country = prof.country_name or COUNTRY_NAMES.get(code) or "Pays non détecté"
        place = (prof.geo_city + ", " + country) if prof.geo_city else country
        rows.append({
            "name": prof.name,
            "username": prof.user.username,
            "flag": _flag_emoji(code),
            "place": place,
            "country": country,
            "city": prof.geo_city or "",
            "joined": prof.user.date_joined,
            "last_seen": prof.last_seen,
            "online": prof.is_online,
            "url": reverse("profile", args=[prof.user.username]),
        })
    return rows


@login_required
def admin_stats_detail(request, section, value=None):
    """Listes réelles derrière chaque statistique du tableau de bord (administrateur seul)."""
    _staff_only(request)
    from datetime import timedelta

    now = timezone.now()
    today = timezone.localdate()
    profiles = Profile.objects.filter(user__isnull=False)
    title = "Statistiques de LineUp"
    subtitle = ""
    rows = []
    new_rows = []
    active_rows = []
    extra = None

    if section == "inscrits":
        title = "Tous les utilisateurs inscrits"
        qs = profiles.order_by("-user__date_joined")
        subtitle = f"{qs.count()} compte(s) au total"
        rows = _people_rows(qs)
    elif section == "en-ligne":
        title = "Utilisateurs en ligne maintenant"
        qs = profiles.filter(last_seen__gte=now - timedelta(minutes=2)).order_by("-last_seen")
        subtitle = f"{qs.count()} personne(s) active(s) à l'instant"
        rows = _people_rows(qs)
    elif section == "nouveaux":
        qs = profiles
        if value == "aujourdhui":
            title = "Nouveaux inscrits aujourd'hui"
            qs = qs.filter(user__date_joined__gte=_start_of_day(today))
        elif value == "7j":
            title = "Nouveaux inscrits sur 7 jours"
            qs = qs.filter(user__date_joined__gte=now - timedelta(days=7))
        elif value == "30j":
            title = "Nouveaux inscrits sur 30 jours"
            qs = qs.filter(user__date_joined__gte=now - timedelta(days=30))
        qs = qs.order_by("-user__date_joined")
        subtitle = f"{qs.count()} inscription(s)"
        rows = _people_rows(qs)
    elif section == "actifs":
        qs = profiles
        if value == "aujourdhui":
            title = "Actifs aujourd'hui"
            qs = qs.filter(last_seen__gte=_start_of_day(today))
        elif value == "7j":
            title = "Actifs sur 7 jours"
            qs = qs.filter(last_seen__gte=now - timedelta(days=7))
        elif value == "30j":
            title = "Actifs sur 30 jours"
            qs = qs.filter(last_seen__gte=now - timedelta(days=30))
        qs = qs.order_by("-last_seen")
        subtitle = f"{qs.count()} personne(s) connectée(s) sur la période"
        rows = _people_rows(qs)
    else:
        raise Http404

    return render(request, "accounts/admin_stats_detail.html", {
        "title": title,
        "subtitle": subtitle,
        "rows": rows,
        "total": None,
        "today": today,
    })


@login_required
def admin_stats_country(request, code):
    """Tous les utilisateurs d'un pays (ou pays non détecté)."""
    _staff_only(request)
    from config.geo import COUNTRY_NAMES

    profiles = Profile.objects.filter(user__isnull=False)
    if code.lower() == "inconnu":
        qs = profiles.filter(country="").order_by("-user__date_joined")
        label = "Pays non détecté"
        flag = "🌍"
    else:
        code = code.upper()[:2]
        qs = profiles.filter(country=code).order_by("-user__date_joined")
        label = COUNTRY_NAMES.get(code, code)
        flag = _flag_emoji(code)
    total = qs.count()
    row = qs.first()
    if total and row and row.country_name:
        label = row.country_name
    return render(request, "accounts/admin_stats_detail.html", {
        "title": f"Utilisateurs · {label}",
        "subtitle": f"{total} compte(s) dans ce pays",
        "rows": _people_rows(qs),
        "total": total,
        "flag": flag,
        "today": timezone.localdate(),
    })


@login_required
def admin_stats_day(request, jour):
    """Détail d'une journée : nouveaux inscrits et actifs ce jour-là."""
    _staff_only(request)
    from datetime import date, datetime, time as dtime, timedelta

    from .models import DailyActivity

    try:
        day = datetime.strptime(jour, "%Y-%m-%d").date()
    except ValueError:
        raise Http404
    if day > timezone.localdate():
        raise Http404
    start = _start_of_day(day)
    end = start + timedelta(days=1)
    profiles = Profile.objects.filter(user__isnull=False)
    new_qs = profiles.filter(user__date_joined__gte=start, user__date_joined__lt=end).order_by("-user__date_joined")
    active_ids = list(DailyActivity.objects.filter(day=day).values_list("user_id", flat=True))
    active_qs = profiles.filter(user_id__in=active_ids).order_by("-last_seen") if active_ids else profiles.none()
    return render(request, "accounts/admin_stats_detail.html", {
        "title": f"Activité du {day.strftime('%d/%m/%Y')}",
        "subtitle": f"{new_qs.count()} nouveau(x) inscrit(s) · {len(active_ids)} actif(s) ce jour-là",
        "new_rows": _people_rows(new_qs),
        "active_rows": _people_rows(active_qs),
        "rows": [],
        "total": None,
        "day": day,
        "today": timezone.localdate(),
    })


@login_required
def admin_globe(request):
    """Globe en direct : position approximative de chaque utilisateur (administrateur seul)."""
    _staff_only(request)
    return render(request, "accounts/admin_globe.html", {"today": timezone.localdate()})


@login_required
def admin_globe_data(request):
    """Données JSON du globe (rafraîchies toutes les 15 s), réservées à l'administrateur."""
    _staff_only(request)
    from config.geo import COUNTRY_NAMES

    now = timezone.now()
    items = []
    online_count = 0
    located = 0
    for prof in Profile.objects.filter(user__isnull=False).select_related("user"):
        code = (prof.country or "").upper()
        online = prof.is_online
        if online:
            online_count += 1
        if prof.geo_lat is not None and prof.geo_lon is not None:
            located += 1
        items.append({
            "id": prof.user_id,
            "name": prof.name,
            "username": prof.user.username,
            "city": prof.geo_city or "",
            "country": prof.country_name or COUNTRY_NAMES.get(code) or "Pays non détecté",
            "code": code,
            "lat": prof.geo_lat,
            "lon": prof.geo_lon,
            "source": prof.geo_source or ("ip" if prof.geo_lat is not None else ""),
            "acc": prof.geo_accuracy,
            "pos_time": timezone.localtime(prof.geo_updated).strftime("%H:%M") if prof.geo_updated else "",
            "online": online,
            "seen": timezone.localtime(prof.last_seen).strftime("%d/%m %H:%M") if prof.last_seen else "",
            "online_since": timezone.localtime(prof.last_seen).strftime("%H:%M") if prof.last_seen else "",
            "url": reverse("profile", args=[prof.user.username]),
        })
    items.sort(key=lambda x: (not x["online"], x["name"].lower()))
    return JsonResponse({
        "time": timezone.localtime(now).strftime("%H:%M:%S"),
        "total": len(items),
        "online": online_count,
        "located": located,
        "users": items,
    })


# ---------------------------------------------------------------------------
# Double authentification des administrateurs (code TOTP à 6 chiffres)
# ---------------------------------------------------------------------------

def _twofa_account(request):
    user = request.user
    if not user.is_authenticated or not (user.is_staff or user.is_superuser):
        raise Http404
    return user


def _twofa_profile(user):
    prof, _created = Profile.objects.get_or_create(user=user)
    return prof


def _twofa_redirect(request):
    target = request.session.pop("lu_2fa_next", "") or ""
    if target and target.startswith("/") and not target.startswith("//"):
        return redirect(target)
    if request.user.is_staff or request.user.is_superuser:
        return redirect("/admin/")
    return redirect("inbox")


@login_required
def two_factor_setup(request):
    """Première connexion d'un administrateur : activer le code à 6 chiffres."""
    from .twofa import (
        generate_backup_codes,
        generate_secret,
        hash_backup_codes,
        pretty_secret,
        provisioning_uri,
        qr_data_uri,
        verify_code,
    )

    user = _twofa_account(request)
    prof = _twofa_profile(user)
    if prof.totp_enabled and prof.totp_secret:
        return redirect("two_factor_verify")
    if not prof.totp_secret:
        prof.totp_secret = generate_secret()
        prof.totp_enabled = False
        prof.save(update_fields=["totp_secret", "totp_enabled"])
    uri = provisioning_uri(prof.totp_secret, user.username)
    error = ""
    backup_codes = None
    if request.method == "POST":
        matched = verify_code(prof.totp_secret, request.POST.get("code", ""))
        if matched is None:
            error = "Code incorrect. Vérifiez l'heure de votre téléphone puis réessayez."
        else:
            backup_codes = generate_backup_codes()
            prof.totp_enabled = True
            prof.totp_confirmed_at = timezone.now()
            prof.totp_last_step = matched
            prof.totp_backup_codes = hash_backup_codes(backup_codes)
            prof.save(update_fields=[
                "totp_enabled", "totp_confirmed_at", "totp_last_step", "totp_backup_codes",
            ])
            request.session["lu_2fa_ok"] = True
            messages.success(request, "Double authentification activée.")
    return render(request, "accounts/two_factor_setup.html", {
        "secret_pretty": pretty_secret(prof.totp_secret),
        "qr_data": qr_data_uri(uri),
        "error": error,
        "backup_codes": backup_codes,
        "is_setup": True,
    })


@login_required
def two_factor_verify(request):
    """Deuxième étape de connexion : code à 6 chiffres ou code de secours."""
    from .twofa import consume_backup_code, verify_code

    user = _twofa_account(request)
    if request.session.get("lu_2fa_ok"):
        return _twofa_redirect(request)
    prof = _twofa_profile(user)
    if not (prof.totp_enabled and prof.totp_secret):
        return redirect("two_factor_setup")
    error = ""
    if request.method == "POST":
        key = f"lu-2fa-fail:{user.pk}"
        tries = cache.get(key, 0)
        if tries >= 6:
            error = "Trop de codes incorrects. Réessayez dans 10 minutes."
        else:
            raw = request.POST.get("code", "")
            matched = verify_code(prof.totp_secret, raw, last_step=prof.totp_last_step)
            if matched is not None:
                try:
                    cache.delete(key)
                except Exception:
                    pass
                prof.totp_last_step = matched
                prof.save(update_fields=["totp_last_step"])
                request.session["lu_2fa_ok"] = True
                return _twofa_redirect(request)
            remaining, used_backup = consume_backup_code(prof.totp_backup_codes, raw)
            if used_backup:
                try:
                    cache.delete(key)
                except Exception:
                    pass
                prof.totp_backup_codes = remaining
                prof.save(update_fields=["totp_backup_codes"])
                request.session["lu_2fa_ok"] = True
                messages.success(request, "Code de secours utilisé. Il ne fonctionnera plus.")
                return _twofa_redirect(request)
            try:
                cache.set(key, tries + 1, 600)
            except Exception:
                pass
            error = "Code incorrect ou déjà utilisé. Réessayez."
    return render(request, "accounts/two_factor_verify.html", {
        "error": error,
        "is_setup": False,
    })


class LineUpPasswordResetView(PasswordResetView):
    """Réinitialisation du mot de passe : expéditeur pris dans la configuration e-mail."""

    def get_from_email(self):
        try:
            from config.mail_backend import get_mail_config

            conf = get_mail_config()
            if conf and conf.get("from_email"):
                return conf["from_email"]
        except Exception:
            pass
        return super().get_from_email()

    def form_valid(self, form):
        try:
            return super().form_valid(form)
        except Exception:
            messages.error(
                self.request,
                "L'envoi de l'e-mail a échoué. L'administrateur doit vérifier la configuration e-mail dans LineUp (Administration → E-mails).",
            )
            return redirect("password_reset")


@login_required
def admin_email_settings(request):
    """Administration → E-mails : l'administrateur branche Brevo (API HTTPS, compatible Render gratuit)."""
    _staff_only(request)
    from django.core.mail import EmailMessage

    from config.mail_backend import encrypt_password, get_mail_config

    from .models import MailSettings

    conf = MailSettings.objects.order_by("-pk").first() or MailSettings()
    error = ""
    posted_username = ""
    posted_from = ""
    if request.method == "POST":
        action = request.POST.get("action") or "save"
        if action == "delete":
            MailSettings.objects.all().delete()
            messages.success(request, "Configuration e-mail supprimée. Aucun e-mail ne sera plus envoyé.")
            return redirect("admin_email_settings")
        posted_username = (request.POST.get("username") or "").strip()
        posted_from = (request.POST.get("from_email") or "").strip()
        raw = "".join((request.POST.get("password") or "").split()).strip('"').strip("'")
        if not posted_username or "@" not in posted_username or "." not in posted_username.split("@")[-1]:
            error = "Entrez une adresse Gmail complète, par exemple nom@gmail.com."
        elif not raw and not conf.password_enc:
            error = "Collez la clé API Brevo (elle commence par xkeysib-)."
        elif raw and raw.startswith("xsmtpsib-"):
            error = "Vous avez collé une clé SMTP. Il faut la clé API : dans Brevo → SMTP & API → onglet API Keys → Generate a new API key (elle commence par xkeysib-)."
        elif raw and not raw.startswith("xkeysib-"):
            error = "Cette clé ne ressemble pas à une clé API Brevo : elle doit commencer par xkeysib-. Générez-la dans Brevo → SMTP & API → onglet API Keys."
        elif raw and len(raw) < 20:
            error = "La clé API Brevo est incomplète. Copiez-la en entier depuis Brevo."
        else:
            conf.host = "api.brevo.com"
            conf.port = 443
            conf.username = posted_username
            if raw:
                conf.password_enc = encrypt_password(raw)
            if posted_from and "@" not in posted_from:
                conf.from_email = posted_from + " <" + posted_username + ">"
            else:
                conf.from_email = posted_username
            conf.save()
            cfg = get_mail_config()
            try:
                EmailMessage(
                    subject="LineUp — e-mail de test",
                    body=(
                        "Bonjour,\n\nCet e-mail de test confirme que LineUp peut désormais envoyer des e-mails "
                        "(réinitialisation du mot de passe, alertes).\n\nAucune action n'est nécessaire : tout fonctionne.\n\n— LineUp"
                    ),
                    from_email=(cfg or {}).get("from_email") or posted_username,
                    to=[posted_username],
                ).send(fail_silently=False)
                messages.success(
                    request,
                    "C'est enregistré. Un e-mail de test part maintenant vers " + posted_username + " : ouvrez votre boîte de réception (et les courriers indésirables).",
                )
                return redirect("admin_email_settings")
            except Exception as exc:
                text = str(exc)
                low = text.lower()
                hint = "L'envoi a échoué. Vérifiez l'adresse Gmail et la clé API Brevo."
                if "401" in text or "unauthorized" in low or ("key" in low and "api" in low) or "xkeysib" in low:
                    hint = "Brevo n'a pas reconnu la clé API : recopiez-la en entier (elle commence par xkeysib-), ou générez-en une nouvelle dans Brevo → SMTP & API → API Keys."
                elif "sender" in low or "not valid" in low or "invalid" in low or "unrecognised" in low or "unrecognized" in low or "verified" in low:
                    hint = "L'adresse Gmail n'est pas encore vérifiée dans Brevo : ouvrez brevo.com → Expéditeurs (Senders) → ajoutez votre Gmail, puis cliquez sur le lien de confirmation reçu par e-mail."
                elif "getaddrinfo" in low or "timed out" in low or "timeout" in low or "network" in low or "urlopen" in low:
                    hint = "Impossible de joindre Brevo pour le moment. Réessayez dans un instant."
                MailSettings.objects.all().delete()
                extra = (" Longueur de la clé reçue : " + str(len(raw)) + " caractères.") if ("401" in text and raw) else ""
                error = hint + extra + " (Détail technique : " + text[:200] + ")"
    configured = bool(get_mail_config())
    current = MailSettings.objects.order_by("-pk").first() if configured else None
    display = ""
    if current and "<" in (current.from_email or ""):
        display = current.from_email.split("<")[0].strip()
    return render(
        request,
        "accounts/admin_email_settings.html",
        {
            "configured": configured,
            "current_username": (current.username if current else posted_username),
            "username_value": posted_username if request.method == "POST" else ((current.username if current else "") or ""),
            "from_value": posted_from if request.method == "POST" else display,
            "error": error,
        },
    )


@login_required
def admin_push_settings(request):
    """Administration → Notifications push : cle du compte de service Firebase."""
    _staff_only(request)
    import json

    from config.mail_backend import encrypt_password

    from notifications.models import DeviceToken, PushSettings
    from notifications.push import get_push_config, send_push

    error = ""
    if request.method == "POST":
        action = request.POST.get("action") or "save"
        if action == "delete":
            PushSettings.objects.all().delete()
            messages.success(request, "Configuration push supprimée. Aucune notification push ne sera plus envoyée.")
            return redirect("admin_push_settings")
        if action == "test":
            tokens = list(DeviceToken.objects.filter(user=request.user).values_list("token", flat=True))
            if not tokens:
                messages.error(
                    request,
                    "Aucun appareil enregistré pour votre compte. Installez LineUp 1.8, connectez-vous avec votre compte, puis réessayez.",
                )
            else:
                sent = send_push(
                    tokens,
                    "LineUp",
                    "Ceci est une notification de test : les notifications push fonctionnent.",
                    url="/notifications/",
                    kind="system",
                )
                if sent > 0:
                    messages.success(request, "Notification de test envoyée à " + str(sent) + " appareil(s). Regardez votre téléphone.")
                else:
                    messages.error(
                        request,
                        "L'envoi du test a échoué. Vérifiez que la clé de service Firebase est bien enregistrée et que le projet est actif.",
                    )
            return redirect("admin_push_settings")
        raw = ""
        upload = request.FILES.get("service_account")
        if upload is not None:
            try:
                raw = upload.read().decode("utf-8", "replace")
            except Exception:
                raw = ""
        if not raw.strip():
            raw = request.POST.get("json_text") or ""
        raw = raw.strip()
        if not raw:
            error = "Choisissez le fichier JSON de clé de service Firebase (ou collez son contenu)."
        else:
            try:
                info = json.loads(raw)
            except Exception:
                info = None
                error = "Le contenu n'est pas un fichier JSON valide."
            if info is not None:
                ok = (
                    isinstance(info, dict)
                    and info.get("type") == "service_account"
                    and info.get("client_email")
                    and info.get("private_key")
                    and info.get("project_id")
                )
                if not ok:
                    error = "Ce JSON n'est pas une clé de compte de service Firebase. Dans Firebase : Paramètres du projet → Comptes de service → Générer une nouvelle clé privée."
                else:
                    row = PushSettings.objects.order_by("-pk").first() or PushSettings()
                    row.project_id = str(info.get("project_id"))[:100]
                    row.service_account_enc = encrypt_password(raw)
                    row.save()
                    messages.success(request, "Clé Firebase enregistrée. Vous pouvez maintenant envoyer une notification de test.")
                    return redirect("admin_push_settings")
    conf = get_push_config()
    row = PushSettings.objects.order_by("-pk").first() if conf else None
    return render(
        request,
        "accounts/admin_push_settings.html",
        {
            "configured": bool(conf),
            "project_id": row.project_id if row else "",
            "devices": DeviceToken.objects.count(),
            "mine": DeviceToken.objects.filter(user=request.user).count(),
            "error": error,
        },
    )


@login_required
def admin_sauvegarde(request):
    """Administration → Sauvegarde : sauvegarde manuelle et journal des sauvegardes."""
    _staff_only(request)
    from .backup import run_backup
    from .models import BackupRecord

    if request.method == "POST":
        record = run_backup(reason="manuelle")
        if record.status == "sent":
            messages.success(
                request,
                "Sauvegarde envoyée par e-mail à votre Gmail ("
                + str(max(1, round(record.size_bytes / 1024)))
                + " Ko compressés). Vérifiez votre boîte de réception.",
            )
        else:
            messages.error(request, "La sauvegarde a échoué : " + (record.detail or "raison inconnue"))
        return redirect("admin_sauvegarde")
    records = BackupRecord.objects.order_by("-created_at")[:12]
    return render(request, "accounts/admin_backup.html", {"records": records})


def _readable_duration(delta):
    """Transforme une duree en texte simple (ex. : 3 j 4 h)."""
    if delta is None:
        return "—"
    total = max(0, int(delta.total_seconds()))
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days} j {hours} h"
    if hours:
        return f"{hours} h {minutes:02d} min"
    return f"{minutes} min"


def _safe_services(request):
    """Renvoie la liste des services sans jamais faire tomber la page."""
    try:
        return _lineup_services(request)
    except Exception:
        return []


def _lineup_services(request):
    """Vérifie en direct les services qui font tourner LineUp (Render, Neon, GitHub, e-mails, sauvegarde)."""
    import json as _json
    import time as _time
    from urllib import request as _urlreq

    from django.db import connection

    from config.mail_backend import get_mail_config
    from .models import BackupRecord

    services = []

    # 1. Render : le site répond-il ?
    render_ok = False
    render_ms = None
    render_detail = ""
    try:
        site_url = request.build_absolute_uri("/sante/")
        start = _time.monotonic()
        with _urlreq.urlopen(site_url, timeout=4) as resp:
            raw = resp.read(400)
            render_ms = int(round((_time.monotonic() - start) * 1000))
            data = _json.loads(raw.decode("utf-8", "ignore"))
            render_ok = resp.status == 200 and isinstance(data, dict) and data.get("status") == "ok"
        render_detail = ("Réponse en " + str(render_ms) + " ms · site et API en ligne") if render_ok else "Réponse inattendue du site"
    except Exception:
        if render_ms is None:
            render_detail = "Le site ne répond pas pour le moment"
    services.append({
        "key": "render",
        "name": "Render",
        "role": "Hébergement du site web",
        "ok": render_ok,
        "state": "En ligne" if render_ok else "Ne répond pas",
        "detail": render_detail,
    })

    # 2. Neon : la base de données répond-elle et quelle place reste-t-il ?
    neon_ok = False
    neon_ms = None
    neon_detail = "Connexion impossible"
    try:
        start = _time.monotonic()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        neon_ms = int(round((_time.monotonic() - start) * 1000))
        neon_ok = True
        neon_detail = "Réponse en " + str(neon_ms) + " ms"
        if connection.vendor == "postgresql":
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_database_size(current_database())")
                    size_bytes = cursor.fetchone()[0] or 0
                limit = 512 * 1024 * 1024
                pct = round(size_bytes * 100.0 / limit)
                neon_detail += " · stockage " + str(round(size_bytes / (1024 * 1024))) + " Mo sur 500 Mo (" + str(pct) + " %)"
            except Exception:
                pass
    except Exception:
        pass
    services.append({
        "key": "neon",
        "name": "Neon",
        "role": "Base de données PostgreSQL",
        "ok": neon_ok,
        "state": "Connectée" if neon_ok else "En panne",
        "detail": neon_detail,
    })

    # 3. GitHub : version actuellement déployée
    commit = (os.environ.get("RENDER_GIT_COMMIT") or "")[:7]
    branch = os.environ.get("RENDER_GIT_BRANCH") or "main"
    services.append({
        "key": "github",
        "name": "GitHub",
        "role": "Code source et déploiement automatique",
        "ok": bool(commit),
        "state": ("Version " + commit) if commit else "Dépôt relié",
        "detail": "Chaque modification envoyée sur la branche " + branch + " est déployée automatiquement",
    })

    # 4. Brevo : envoi des e-mails
    try:
        conf = get_mail_config()
    except Exception:
        conf = None
    services.append({
        "key": "brevo",
        "name": "Brevo",
        "role": "Envoi des e-mails (comptes, alertes, sauvegardes)",
        "ok": bool(conf),
        "state": "Prêt" if conf else "Non configuré",
        "detail": ("Compte expéditeur : " + str(conf.get("username") or conf.get("from_email") or "réglé")) if conf else "Aucun envoi d'e-mail possible",
    })

    # 5. Sauvegarde automatique vers Gmail
    try:
        last = BackupRecord.objects.order_by("-created_at").first()
        last_ok = BackupRecord.objects.filter(status="sent").order_by("-created_at").first()
        if last is not None and last.status == "sent":
            backup_ok = True
            backup_state = "OK · " + timezone.localtime(last.created_at).strftime("%d/%m %H:%M")
        elif last is not None:
            backup_ok = False
            backup_state = "Échec · " + timezone.localtime(last.created_at).strftime("%d/%m %H:%M")
        else:
            backup_ok = False
            backup_state = "Jamais encore"
        backup_detail = "Chaque nuit à 3 h vers votre Gmail"
        if last_ok is not None:
            backup_detail = "Dernière réussie le " + timezone.localtime(last_ok.created_at).strftime("%d/%m à %H:%M") + " · " + str(round((last_ok.size_bytes or 0) / (1024 * 1024), 1)).replace(".", ",") + " Mo"
            if last is not None and last.status != "sent" and last.detail:
                backup_detail += " · Dernier souci : " + str(last.detail)[:120]
        services.append({
            "key": "backup",
            "name": "Sauvegarde Gmail",
            "role": "Copie complète de la base chaque nuit",
            "ok": backup_ok,
            "state": backup_state,
            "detail": backup_detail,
        })
    except Exception:
        services.append({
            "key": "backup",
            "name": "Sauvegarde Gmail",
            "role": "Copie complète de la base chaque nuit",
            "ok": False,
            "state": "Indisponible",
            "detail": "Vérification impossible pour le moment",
        })
    return services


@login_required
def admin_database_services(request):
    """Petit relevé en direct des services de LineUp, rafraîchi par la page Base de données."""
    _staff_only(request)
    from django.http import JsonResponse

    try:
        from .monitoring import sample_service

        sample_service()
    except Exception:
        pass
    return JsonResponse({
        "services": _lineup_services(request),
        "at": timezone.localtime().strftime("%H:%M:%S"),
    })


@login_required
def admin_security(request):
    """Administration → Sécurité : détection d'intrusion, blocages et alertes."""
    _staff_only(request)

    from .models import BlockedIP, SecurityEvent
    from .security import KIND_LABELS, alert, describe_device, ensure_tables, log_event, unblock_ip

    try:
        ensure_tables()
    except Exception:
        pass

    if request.method == "POST":
        action = request.POST.get("action") or ""
        if action == "unblock":
            ip = (request.POST.get("ip") or "").strip()
            if ip:
                try:
                    unblock_ip(ip)
                    log_event(
                        "manual_unblock",
                        "info",
                        request=request,
                        detail="Adresse débloquée par l'administrateur : " + ip,
                        action="Déblocage manuel",
                        ip=ip,
                    )
                    messages.success(request, "L'adresse " + ip + " est débloquée.")
                except Exception:
                    messages.error(request, "Le déblocage a échoué. Réessayez.")
            return redirect("admin_security")
        if action == "test":
            from . import security as _sec

            try:
                event = log_event(
                    "test",
                    "warning",
                    request=request,
                    detail="Alerte de test demandée par l'administrateur",
                    action="Aucune (test)",
                )
            except Exception:
                event = None
            try:
                alert(event, force=True)
            except Exception:
                pass
            result = _sec.LAST_ALERT_RESULT or {}
            bits = []
            if result.get("email"):
                bits.append("e-mail envoyé")
            else:
                bits.append("e-mail NON envoyé (" + (result.get("email_error") or "raison inconnue") + ")")
            if result.get("notifications"):
                bits.append("notification LineUp créée pour " + str(result.get("notifications")) + " administrateur")
            else:
                bits.append("notification NON créée (" + (result.get("notif_error") or _sec.LAST_EVENT_ERROR or "aucun administrateur trouvé") + ")")
            text = "Résultat du test : " + " · ".join(bits)
            request.session["lu_sec_test_result"] = text
            if result.get("email"):
                messages.success(request, text)
            else:
                messages.error(request, text)
            return redirect(reverse("admin_security") + "#test-alerte")

    now = timezone.now()
    day_ago = now - timedelta(hours=24)
    events = []
    blocks = []
    stats = {
        "events_24h": 0,
        "critical_24h": 0,
        "blocked_24h": 0,
        "blocks_active": 0,
        "last_when": "",
    }
    error_note = ""
    try:
        raw_events = list(SecurityEvent.objects.order_by("-created_at")[:40])
        for e in raw_events:
            where = ", ".join([part for part in [e.city, e.country] if part])
            events.append({
                "kind_label": KIND_LABELS.get(e.kind, e.kind),
                "level": e.level,
                "ip": e.ip or "—",
                "where": where or "Localisation inconnue",
                "device": describe_device(e.user_agent),
                "path": e.path,
                "detail": e.detail,
                "action": e.action,
                "blocked": e.blocked,
                "username": e.username,
                "when": timezone.localtime(e.created_at).strftime("%d/%m %H:%M"),
            })
        for b in BlockedIP.objects.order_by("-created_at")[:60]:
            active = bool(b.permanent or b.blocked_until is None or b.blocked_until > now)
            if not active:
                continue
            blocks.append({
                "ip": b.ip,
                "reason": b.reason or "Activité suspecte",
                "hits": b.hits,
                "until": "Définitif" if (b.permanent or b.blocked_until is None) else timezone.localtime(b.blocked_until).strftime("%d/%m à %H:%M"),
                "since": timezone.localtime(b.created_at).strftime("%d/%m %H:%M"),
            })
        last = raw_events[0] if raw_events else None
        stats = {
            "events_24h": SecurityEvent.objects.filter(created_at__gte=day_ago).count(),
            "critical_24h": SecurityEvent.objects.filter(created_at__gte=day_ago, level="critical").count(),
            "blocked_24h": SecurityEvent.objects.filter(created_at__gte=day_ago, blocked=True).count(),
            "blocks_active": len(blocks),
            "last_when": timezone.localtime(last.created_at).strftime("%d/%m · %H:%M") if last is not None else "",
        }
    except Exception as exc:
        error_note = str(exc).split("\n")[0][:220]

    mail_ready = False
    try:
        from config.mail_backend import get_mail_config

        mail_ready = bool(get_mail_config())
    except Exception:
        mail_ready = False
    context = {
        "events": events,
        "blocks": blocks,
        "mail_ready": mail_ready,
        "stats": stats,
        "error_note": error_note,
        "now": now,
    }
    try:
        context["test_result"] = request.session.pop("lu_sec_test_result", "")
    except Exception:
        context["test_result"] = ""
    return render(request, "accounts/admin_security.html", context)


@login_required
def admin_database(request):
    """Administration → Base de données : état réel, tables, sauvegardes et médias."""
    _staff_only(request)
    try:
        from .monitoring import sample_service

        sample_service()
    except Exception:
        pass
    import time as _time

    from django.apps import apps as django_apps
    from django.db import connection
    from django.db.migrations.recorder import MigrationRecorder
    from django.db.models import Count, Sum

    from .models import BackupRecord, StoredFile

    LABELS = {"auth_user": "Utilisateurs (comptes)"}
    EXCLUDED_APPS = {"contenttypes", "sessions", "admin"}
    now = timezone.now()
    info = {
        "ok": False,
        "error": "",
        "latency_ms": None,
        "version": "",
        "engine": connection.vendor,
        "db_name": connection.settings_dict.get("NAME") or "—",
        "host": connection.settings_dict.get("HOST") or "—",
        "uptime_text": "—",
        "connections": None,
        "size_total": None,
    }
    tables = []
    total_rows = 0

    try:
        start = _time.monotonic()
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        info["latency_ms"] = int(round((_time.monotonic() - start) * 1000))
        info["ok"] = True
    except Exception as exc:
        info["error"] = str(exc)[:200]

    sizes = {}
    if info["ok"] and connection.vendor == "postgresql":
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT version()")
                info["version"] = (cursor.fetchone()[0] or "").split(" on ")[0]
                cursor.execute("SELECT now() - pg_postmaster_start_time()")
                info["uptime_text"] = _readable_duration(cursor.fetchone()[0])
                cursor.execute("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()")
                info["connections"] = cursor.fetchone()[0]
                cursor.execute("SELECT pg_database_size(current_database())")
                info["size_total"] = cursor.fetchone()[0]
                cursor.execute("SELECT relname, pg_total_relation_size(relid) FROM pg_stat_user_tables")
                sizes = {row[0]: row[1] for row in cursor.fetchall()}
        except Exception:
            sizes = {}

    for model in django_apps.get_models():
        meta = model._meta
        if meta.app_label in EXCLUDED_APPS or meta.auto_created or meta.proxy:
            continue
        table = meta.db_table
        try:
            rows = model.objects.count()
        except Exception:
            continue
        label = LABELS.get(table) or str(meta.verbose_name_plural).strip().capitalize()
        tables.append({"table": table, "label": label, "rows": rows, "size": sizes.get(table)})
        total_rows += rows

    tables.sort(key=lambda item: (-(item["size"] or 0), -item["rows"]))
    known_sizes = [item["size"] for item in tables if item["size"] is not None]
    biggest = max(known_sizes) if known_sizes else 0
    for item in tables:
        item["pct"] = round((item["size"] or 0) * 100 / biggest, 1) if biggest else 0

    media = StoredFile.objects.aggregate(n=Count("id"), total=Sum("size"))
    try:
        migrations_count = MigrationRecorder.Migration.objects.count()
        last_migration = MigrationRecorder.Migration.objects.order_by("-applied").first()
    except Exception:
        migrations_count = 0
        last_migration = None

    context = {
        "services": _safe_services(request),
        "svc_at": timezone.localtime(now).strftime("%H:%M:%S"),
        "info": info,
        "tables": tables,
        "tables_count": len(tables),
        "total_rows": total_rows,
        "media_count": media.get("n") or 0,
        "media_size": media.get("total") or 0,
        "last_backup": BackupRecord.objects.order_by("-created_at").first(),
        "last_ok_backup": BackupRecord.objects.filter(status="sent").order_by("-created_at").first(),
        "backup_count": BackupRecord.objects.count(),
        "migrations_count": migrations_count,
        "last_migration": last_migration,
        "now": now,
    }
    return render(request, "accounts/admin_database.html", context)


@login_required
def admin_monitor(request):
    """Administration → Surveillance : centre d'alertes, modération, sessions, erreurs, infrastructure."""
    _staff_only(request)

    from django.contrib.auth.models import User
    from django.contrib.sessions.models import Session
    from django.db.models import Count

    from . import monitoring as mon
    from .models import MonitorEvent, MonitorSetting, Report, SecurityEvent, ServiceSample
    from .security import KIND_LABELS, describe_device

    try:
        mon.ensure_monitor_tables()
    except Exception:
        pass

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        try:
            if action == "ack":
                SecurityEvent.objects.filter(pk=request.POST.get("pk")).update(acknowledged=True, acknowledged_at=timezone.now())
                cache.delete("lu-mon-alert-badge")
                messages.success(request, "Alerte marquée comme traitée.")
            elif action == "ack_all":
                SecurityEvent.objects.filter(acknowledged=False).update(acknowledged=True, acknowledged_at=timezone.now())
                cache.delete("lu-mon-alert-badge")
                messages.success(request, "Toutes les alertes sont marquées comme traitées.")
            elif action == "report_done":
                Report.objects.filter(pk=request.POST.get("pk")).update(treated=True)
                messages.success(request, "Signalement classé.")
            elif action == "report_warn":
                report = Report.objects.filter(pk=request.POST.get("pk")).select_related("target").first()
                if report:
                    Report.objects.filter(pk=report.pk).update(treated=True)
                    notify(report.target, request.user, "system", "Avertissement de l'administration LineUp : votre compte a été signalé. Merci de respecter les règles de bonne conduite.", "/")
                    messages.success(request, "Avertissement envoyé à " + report.target.username + ".")
                else:
                    messages.error(request, "Signalement introuvable.")
            elif action == "report_disable":
                report = Report.objects.filter(pk=request.POST.get("pk")).select_related("target").first()
                if report and not (report.target.is_staff or report.target.is_superuser):
                    report.target.is_active = False
                    report.target.save(update_fields=["is_active"])
                    Report.objects.filter(pk=report.pk).update(treated=True)
                    messages.success(request, "Le compte " + report.target.username + " est désactivé.")
                else:
                    messages.error(request, "Ce compte ne peut pas être désactivé.")
            elif action == "user_enable":
                user = User.objects.filter(pk=request.POST.get("pk")).first()
                if user:
                    user.is_active = True
                    user.save(update_fields=["is_active"])
                    messages.success(request, "Le compte " + user.username + " est réactivé.")
                else:
                    messages.error(request, "Compte introuvable.")
            elif action == "disconnect_user":
                uid = str(request.POST.get("pk") or "")
                removed = 0
                current_key = getattr(request.session, "session_key", "")
                for sess in Session.objects.filter(expire_date__gt=timezone.now()):
                    try:
                        data = sess.get_decoded()
                    except Exception:
                        continue
                    if str(data.get("_auth_user_id") or "") == uid:
                        if sess.session_key == current_key:
                            continue
                        sess.delete()
                        removed += 1
                messages.success(request, str(removed) + " session(s) déconnectée(s).")
            elif action == "resolve":
                MonitorEvent.objects.filter(pk=request.POST.get("pk")).update(resolved=True)
                messages.success(request, "Événement marqué comme traité.")
            elif action == "resolve_all":
                MonitorEvent.objects.filter(resolved=False).update(resolved=True)
                messages.success(request, "Tous les événements sont marqués comme traités.")
            elif action == "maintenance_on":
                mon.set_maintenance(True)
                messages.success(request, "Mode urgence activé : les visiteurs voient « LineUp revient très vite ». Vous gardez l'accès.")
            elif action == "maintenance_off":
                mon.set_maintenance(False)
                messages.success(request, "Mode urgence désactivé : LineUp est de nouveau ouvert à tous.")
            elif action == "sample_now":
                mon.sample_service(force=True)
                messages.success(request, "Relevé de santé effectué.")
            elif action == "restore":
                upload = request.FILES.get("backup_file")
                if not upload:
                    messages.error(request, "Choisissez d'abord un fichier de sauvegarde (.txt, .gz ou .json).")
                else:
                    try:
                        count = mon.restore_backup(upload)
                        messages.success(request, "Sauvegarde restaurée : " + str(count) + " enregistrements relus.")
                    except Exception as exc:
                        messages.error(request, "Restauration impossible : " + str(exc).split("\n")[0][:160])
            else:
                messages.error(request, "Action inconnue.")
        except Exception as exc:
            messages.error(request, "Action impossible : " + str(exc).split("\n")[0][:140])
        return redirect("admin_monitor")

    now = timezone.now()
    day_ago = now - timedelta(hours=24)
    try:
        mon.sample_service()
    except Exception:
        pass

    ctx = {
        "now": now,
        "error_note": "",
        "alerts": [],
        "alerts_unread": 0,
        "reports": [],
        "reports_open": 0,
        "disabled_users": [],
        "sessions": [],
        "sessions_total": 0,
        "devices": {},
        "errors": [],
        "actions": [],
        "bars": [],
        "infra": {},
        "maintenance": False,
    }
    try:
        ctx["maintenance"] = mon.maintenance_on()
    except Exception:
        pass

    try:
        unread = SecurityEvent.objects.filter(acknowledged=False).order_by("-created_at")[:20]
        recent_ack = SecurityEvent.objects.filter(acknowledged=True).order_by("-created_at")[:8]
        ctx["alerts_unread"] = SecurityEvent.objects.filter(acknowledged=False).count()
        for e in list(unread) + list(recent_ack):
            where = ", ".join([p for p in [e.city, e.country] if p])
            ctx["alerts"].append({
                "pk": e.pk,
                "kind": KIND_LABELS.get(e.kind, e.kind),
                "level": e.level,
                "ip": e.ip or "—",
                "where": where or "Localisation inconnue",
                "device": describe_device(e.user_agent),
                "detail": e.detail,
                "action": e.action,
                "acknowledged": e.acknowledged,
                "when": timezone.localtime(e.created_at).strftime("%d/%m %H:%M"),
            })
        ctx["alerts"].sort(key=lambda a: a["acknowledged"])
    except Exception as exc:
        ctx["error_note"] = str(exc).split("\n")[0][:150]

    try:
        ctx["reports_open"] = Report.objects.filter(treated=False).count()
        for r in Report.objects.filter(treated=False).select_related("reporter", "target").order_by("-created_at")[:30]:
            ctx["reports"].append({
                "pk": r.pk,
                "reporter": r.reporter.username,
                "target": r.target.username,
                "target_pk": r.target.pk,
                "reason": r.get_reason_display(),
                "details": r.details,
                "when": timezone.localtime(r.created_at).strftime("%d/%m %H:%M"),
            })
        for u in User.objects.filter(is_active=False).order_by("-date_joined")[:20]:
            ctx["disabled_users"].append({
                "pk": u.pk,
                "username": u.username,
                "when": timezone.localtime(u.date_joined).strftime("%d/%m/%Y"),
            })
    except Exception:
        pass

    try:
        current_key = getattr(request.session, "session_key", "")
        grouped = {}
        total = 0
        for sess in Session.objects.filter(expire_date__gt=now).order_by("-expire_date")[:150]:
            try:
                data = sess.get_decoded()
            except Exception:
                continue
            uid = str(data.get("_auth_user_id") or "")
            if not uid:
                continue
            total += 1
            item = grouped.setdefault(uid, {"pk": uid, "count": 0, "exp": sess.expire_date, "current": False})
            item["count"] += 1
            if sess.session_key == current_key:
                item["current"] = True
            if sess.expire_date > item["exp"]:
                item["exp"] = sess.expire_date
        users = User.objects.in_bulk([int(k) for k in grouped.keys() if k.isdigit()])
        for uid, item in grouped.items():
            u = users.get(int(uid)) if uid.isdigit() else None
            item["username"] = u.username if u else "Compte supprimé"
            item["exp"] = timezone.localtime(item["exp"]).strftime("%d/%m %H:%M")
            ctx["sessions"].append(item)
        ctx["sessions"].sort(key=lambda s: (-s["count"], s["username"]))
        ctx["sessions_total"] = total
    except Exception:
        pass

    try:
        from notifications.models import DeviceToken

        counts = DeviceToken.objects.values("user_id").annotate(n=Count("id"))
        ctx["devices"] = {str(row["user_id"]): row["n"] for row in counts}
        for item in ctx["sessions"]:
            item["devices"] = ctx["devices"].get(str(item.get("pk")), 0)
    except Exception:
        pass

    try:
        for e in MonitorEvent.objects.filter(kind__in=["error", "slow"]).order_by("-created_at")[:30]:
            ctx["errors"].append({
                "pk": e.pk,
                "kind": e.get_kind_display(),
                "is_error": e.kind == "error",
                "path": e.path or "—",
                "message": e.message,
                "detail": (e.detail or "").strip().split("\n")[-1][:160] if e.detail else "",
                "status": e.status_code or "",
                "duration": e.duration_ms,
                "resolved": e.resolved,
                "when": timezone.localtime(e.created_at).strftime("%d/%m %H:%M"),
            })
        for e in MonitorEvent.objects.filter(kind="action").order_by("-created_at")[:40]:
            ctx["actions"].append({
                "actor": e.actor or "—",
                "path": e.path,
                "message": e.message,
                "status": e.status_code or "",
                "ip": e.ip or "—",
                "when": timezone.localtime(e.created_at).strftime("%d/%m %H:%M"),
            })
    except Exception:
        pass

    try:
        week_ago = now - timedelta(days=7)
        all_samples = list(ServiceSample.objects.filter(created_at__gte=week_ago).order_by("-created_at")[:3000])
        total_s = len(all_samples)
        ok_s = sum(1 for s in all_samples if s.ok)
        uptime = int(round(ok_s * 100 / total_s)) if total_s else None
        last = all_samples[0] if all_samples else None
        db_bytes = None
        for s in all_samples:
            if s.db_bytes:
                db_bytes = s.db_bytes
                break
        if db_bytes is None:
            try:
                from django.db import connection

                if connection.vendor == "postgresql":
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_database_size(current_database())")
                        row = cursor.fetchone()
                        db_bytes = int(row[0]) if row and row[0] is not None else None
            except Exception:
                db_bytes = None
        recent = list(reversed(all_samples[:24]))
        max_lat = max([s.latency_ms or 0 for s in recent] or [1]) or 1
        for s in recent:
            lat = s.latency_ms or 0
            if not s.ok:
                ctx["bars"].append({"h": 100, "ok": False, "title": "Hors ligne"})
            else:
                ctx["bars"].append({"h": max(8, int(round(lat * 100 / max_lat))), "ok": True, "title": str(lat) + " ms"})
        latencies = [s.latency_ms for s in all_samples[:60] if s.ok and s.latency_ms is not None]
        ctx["infra"] = {
            "uptime": uptime,
            "samples": total_s,
            "last_ok": bool(last.ok) if last else None,
            "last_latency": last.latency_ms if last else None,
            "last_when": timezone.localtime(last.created_at).strftime("%d/%m %H:%M") if last else "",
            "avg_latency": int(round(sum(latencies) / len(latencies))) if latencies else None,
            "db_mb": round(db_bytes / 1048576, 1) if db_bytes else None,
            "db_bytes": db_bytes,
            "quota_mb": int(round(mon.QUOTA_BYTES / 1048576)),
            "quota_pct": min(100, int(round(db_bytes * 100 / mon.QUOTA_BYTES))) if db_bytes else None,
        }
    except Exception as exc:
        ctx["infra"] = {"uptime": None, "quota_mb": 500}

    try:
        ctx["errors_24h"] = MonitorEvent.objects.filter(kind="error", created_at__gte=day_ago).count()
        ctx["slow_24h"] = MonitorEvent.objects.filter(kind="slow", created_at__gte=day_ago).count()
        ctx["open_events"] = MonitorEvent.objects.filter(resolved=False).count()
    except Exception:
        ctx["errors_24h"] = 0
        ctx["slow_24h"] = 0
        ctx["open_events"] = 0
    return render(request, "accounts/admin_monitor.html", ctx)


@login_required
def admin_monitor_export(request):
    """Téléchargement CSV du journal de surveillance et des incidents de sécurité."""
    _staff_only(request)
    import csv

    from django.http import HttpResponse

    from .models import MonitorEvent, SecurityEvent

    try:
        from .monitoring import ensure_monitor_tables

        ensure_monitor_tables()
    except Exception:
        pass

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="lineup-surveillance.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["famille", "date", "type", "adresse", "acteur", "ip", "niveau_statut", "message"])
    try:
        for e in MonitorEvent.objects.order_by("-created_at")[:1500]:
            writer.writerow([
                "journal",
                timezone.localtime(e.created_at).strftime("%Y-%m-%d %H:%M:%S"),
                e.kind,
                e.path,
                e.actor,
                e.ip,
                e.status_code or "",
                (e.message or "").replace("\n", " ")[:300],
            ])
    except Exception:
        pass
    try:
        for s in SecurityEvent.objects.order_by("-created_at")[:1500]:
            writer.writerow([
                "securite",
                timezone.localtime(s.created_at).strftime("%Y-%m-%d %H:%M:%S"),
                s.kind,
                s.path,
                s.username,
                s.ip,
                s.level,
                (s.detail or "").replace("\n", " ")[:300],
            ])
    except Exception:
        pass
    return response


@login_required
def assistant_home(request):
    """Assistant LineUp : aider à écrire, traduire, proposer des réponses, répondre aux questions sur LineUp (IA Google Gemini)."""
    from . import assistant as ia

    result = ""
    error = ""
    action = "ameliorer"
    text_value = ""
    langue_value = "anglais"
    if request.method == "POST":
        action = (request.POST.get("action") or "ameliorer").strip()
        if action not in ia.ACTIONS:
            action = "ameliorer"
        text_value = request.POST.get("text") or ""
        langue_value = (request.POST.get("langue") or "anglais").strip().lower()
        if langue_value not in ia.LANGUES:
            langue_value = "anglais"
        if not ia.assistant_configured():
            error = "L'assistant n'est pas encore activé. L'administrateur doit enregistrer sa clé Google AI dans Administration → Assistant."
        elif not request.POST.get("accord"):
            error = "Coche la case d'accord : ton texte sera envoyé à l'IA Google pour être traité."
        else:
            try:
                limit_key = "lu-ia:" + str(request.user.pk) + ":" + timezone.now().strftime("%Y%m%d%H")
                count = int(cache.get(limit_key, 0) or 0)
                if count >= 40:
                    raise ia.AssistantError("Tu as atteint la limite de l'assistant pour cette heure. Réessaie un peu plus tard.")
                result, used = ia.assistant_action(action, text_value, langue_value, est_admin=bool(request.user.is_staff))
                if used:
                    langue_value = used
                cache.set(limit_key, count + 1, 3600)
            except ia.AssistantError as exc:
                error = str(exc)
            except Exception:
                error = "L'assistant n'a pas pu répondre. Réessaie dans un instant."
    return render(
        request,
        "accounts/assistant.html",
        {
            "result": result,
            "error": error,
            "action": action,
            "text_value": text_value,
            "langue_value": langue_value,
            "langues": ia.LANGUES,
            "configured": ia.assistant_configured(),
            "est_admin": bool(request.user.is_staff),
        },
    )


@login_required
@require_POST
def assistant_api(request):
    """Point d'entrée JSON de l'assistant pour les boutons IA du fil (publication, commentaire, réaction)."""
    import json as _json

    from . import assistant as ia

    try:
        data = _json.loads((request.body or b"{}").decode("utf-8", "replace"))
    except Exception:
        data = {}
    if not isinstance(data, dict):
        data = {}
    action = str(data.get("action") or "").strip()
    text = str(data.get("text") or "").strip()

    def _err(message):
        return JsonResponse({"ok": False, "error": message})

    if action not in ("ameliorer", "commenter", "reaction"):
        return _err("Demande inconnue.")
    if not data.get("accord"):
        return _err("L'accord est nécessaire pour envoyer ce texte à l'IA Google.")
    if not ia.assistant_configured():
        return _err("L'assistant n'est pas encore activé.")
    try:
        limit_key = "lu-ia:" + str(request.user.pk) + ":" + timezone.now().strftime("%Y%m%d%H")
        count = int(cache.get(limit_key, 0) or 0)
        if count >= 40:
            return _err("Tu as atteint la limite de l'assistant pour cette heure. Réessaie un peu plus tard.")
        result, _used = ia.assistant_action(action, text, "", est_admin=bool(request.user.is_staff))
        cache.set(limit_key, count + 1, 3600)
    except ia.AssistantError as exc:
        return _err(str(exc))
    except Exception:
        return _err("L'assistant n'a pas pu répondre. Réessaie dans un instant.")
    return JsonResponse({"ok": True, "result": result})


@login_required
def admin_assistant(request):
    """Administration → Assistant : l'administrateur enregistre sa clé Google AI (Gemini)."""
    _staff_only(request)
    from . import assistant as ia

    error = ""
    if request.method == "POST":
        action_name = (request.POST.get("action") or "save").strip()
        if action_name == "delete":
            ia.delete_assistant_key()
            messages.success(request, "Clé de l'assistant supprimée. L'assistant est désactivé.")
            return redirect("admin_assistant")
        raw = "".join((request.POST.get("cle") or "").split()).strip('"').strip("'")
        if not raw:
            error = "Colle la clé Google AI (elle commence par AIza)."
        elif len(raw) < 25:
            error = "La clé est incomplète. Copie-la en entier depuis Google AI Studio."
        else:
            ia.save_assistant_key(raw)
            try:
                ia.assistant_action("ameliorer", "Bonjour a tous, je suis content de vous retrouver sur LineUp.")
                messages.success(request, "C'est enregistré et vérifié : l'assistant répond. Ouvre Assistant dans le menu de LineUp pour l'utiliser.")
                return redirect("admin_assistant")
            except ia.AssistantError as exc:
                error = "La clé est enregistrée, mais le test a échoué : " + str(exc)
    return render(
        request,
        "accounts/admin_assistant.html",
        {"configured": ia.assistant_configured(), "error": error},
    )


def _admin_storage_page(request):
    """Écran de stockage (protégé par ses appelants)."""
    from django.core.files.base import ContentFile
    from django.db.models import Count, Sum

    from config.mail_backend import encrypt_password
    from config.media_storage import build_storage, db_config_from_model, upload_bytes

    from .models import MediaSettings, StoredFile

    conf = MediaSettings.objects.order_by("-pk").first() or MediaSettings()
    error = ""
    if request.method == "POST":
        action_name = (request.POST.get("action") or "save").strip()
        if action_name == "delete":
            MediaSettings.objects.all().delete()
            messages.success(request, "Clés du stockage retirées. Les photos restent dans LineUp comme avant.")
            return redirect(request.path)
        if action_name == "migrate":
            cfg = db_config_from_model(conf)
            if not cfg:
                error = "Enregistrez d'abord vos deux clés, puis réessayez."
            else:
                storage = build_storage(cfg)
                copied = 0
                failed = 0
                last_error = ""
                for rec in StoredFile.objects.all().order_by("id")[:20]:
                    name = rec.name
                    try:
                        upload_bytes(storage, name, bytes(rec.content), rec.content_type or None)
                        if not storage.exists(name):
                            raise RuntimeError("Le fichier copié n'a pas été retrouvé sur Supabase.")
                        StoredFile.objects.filter(pk=rec.pk).delete()
                        copied += 1
                    except Exception as exc:
                        failed += 1
                        last_error = str(exc)[:120]
                left = StoredFile.objects.count()
                if left == 0:
                    messages.success(
                        request,
                        "C'est terminé : " + str(copied) + " ancien(s) fichier(s) copié(s) sur Supabase. Toutes vos photos sont maintenant hors de Neon.",
                    )
                else:
                    texte = str(copied) + " fichier(s) copié(s). Il en reste " + str(left) + " dans Neon"
                    if failed:
                        texte += " (" + str(failed) + " ont échoué : " + last_error + ")"
                    messages.success(request, texte + ". Appuyez à nouveau sur le bouton.")
                return redirect(request.path)
        service_key = "".join((request.POST.get("service_key") or "").split()).strip('"').strip("'")
        if not service_key:
            error = "Collez la clé service_role copiée dans Supabase."
        elif not (service_key.startswith("eyJ") or service_key.startswith("sb_secret_")):
            error = "Cette clé ne ressemble pas à la clé service_role. Copiez la valeur affichée à côté de service_role dans Supabase (elle commence par eyJ ou sb_secret_)."
        else:
            candidate = MediaSettings(
                bucket=conf.bucket or MediaSettings._meta.get_field("bucket").default,
                endpoint=conf.endpoint or MediaSettings._meta.get_field("endpoint").default,
                region=conf.region or "eu-central-1",
                public_domain=conf.public_domain or MediaSettings._meta.get_field("public_domain").default,
                access_key_id="service-role",
                secret_enc=encrypt_password(service_key),
            )
            cfg = db_config_from_model(candidate)
            try:
                test = build_storage(cfg)
                upload_bytes(test, "lineup-verification.txt", b"LineUp", "text/plain")
                if not test.exists("lineup-verification.txt"):
                    raise RuntimeError("Le fichier de test n'a pas été retrouvé après l'envoi.")
                test.delete("lineup-verification.txt")
            except Exception as exc:
                msg = str(exc)
                try:
                    err = exc.response.get("Error", {})
                    code = str(err.get("Code", "") or "")
                    detail = str(err.get("Message", "") or "")
                    extra = (code + (" — " + detail if detail else "")).strip(" —")
                    if extra:
                        msg = extra + " | " + msg
                except Exception:
                    pass
                if "NoSuchBucket" in msg or "404" in msg or "Bucket not found" in msg:
                    error = "Le stockage « lineup-media » n'existe pas encore dans Supabase. Ouvrez Supabase → Storage → New bucket, nommez-le lineup-media, cochez « Public bucket », puis réessayez."
                elif "InvalidAccessKeyId" in msg or "SignatureDoesNotMatch" in msg or "403" in msg or "401" in msg or "InvalidJwt" in msg or "Unauthorized" in msg:
                    error = "La clé service_role n'est pas acceptée. Recopiez-la entièrement avec le bouton Copier de Supabase, sans espace."
                else:
                    error = "Connexion à Supabase impossible : " + msg[:160]
            if not error:
                conf.bucket = candidate.bucket
                conf.endpoint = candidate.endpoint
                conf.region = candidate.region
                conf.public_domain = candidate.public_domain
                conf.access_key_id = "service-role"
                conf.secret_enc = candidate.secret_enc
                conf.save()
                messages.success(
                    request,
                    "C'est enregistré et vérifié : LineUp range maintenant les nouvelles photos et vidéos sur Supabase.",
                )
                return redirect(request.path)
    stats = StoredFile.objects.aggregate(n=Count("id"), total=Sum("size"))
    return render(
        request,
        "accounts/admin_storage.html",
        {
            "configured": bool(conf.pk and conf.access_key_id and conf.secret_enc),
            "error": error,
            "media_count": stats.get("n") or 0,
            "media_size": stats.get("total") or 0,
            "bucket": conf.bucket or "lineup-media",
            "endpoint": conf.endpoint or "https://ssnojgiqnegttxwifykm.storage.supabase.co/storage/v1/s3",
            "public_domain": conf.public_domain or "ssnojgiqnegttxwifykm.supabase.co/storage/v1/object/public/lineup-media",
        },
    )


@login_required
def admin_storage(request):
    """Administration → Stockage : l'administrateur colle ses deux clés Supabase."""
    _staff_only(request)
    return _admin_storage_page(request)


def stockage_demarrage(request, token):
    """Lien privé temporaire pour brancher Supabase même sans session administrateur."""
    if token != "9c4e71b2a6f04d58":
        raise Http404
    return _admin_storage_page(request)


@login_required
def admin_connexions(request):
    """Administration → Connexions : tout ce qui est relié à LineUp en un écran."""
    _staff_only(request)
    import time as _time

    from django.db import connection
    from django.db.models import Count, Sum

    from .models import BackupRecord, MailSettings, MediaSettings, StoredFile

    services = []

    # 1. Site Render
    services.append({
        "nom": "Site LineUp",
        "fournisseur": "Render · hébergement de l'application",
        "state": "Fonctionne",
        "ok": True,
        "details": "Le site répond à l'adresse https://lineup-66lo.onrender.com",
        "note": "Offre gratuite : le site s'endort après 15 minutes sans visite et se réveille en une minute environ.",
        "lien": "https://dashboard.render.com",
        "bouton": "Ouvrir Render",
    })

    # 2. Base de données Neon
    db_ok = False
    db_detail = "Connexion impossible"
    db_taille = ""
    try:
        debut = _time.monotonic()
        with connection.cursor() as cur:
            cur.execute("SELECT 1")
            cur.fetchone()
            try:
                cur.execute("SELECT pg_database_size(current_database())")
                octets = cur.fetchone()[0]
                db_taille = " · taille de la base : " + str(round(float(octets) / 1048576.0, 1)) + " Mo"
            except Exception:
                pass
        ms = int((_time.monotonic() - debut) * 1000)
        db_ok = True
        db_detail = "PostgreSQL · réponse en " + str(ms) + " ms" + db_taille
    except Exception as exc:
        db_detail = "Connexion impossible : " + str(exc)[:80]
    services.append({
        "nom": "Base de données",
        "fournisseur": "Neon · PostgreSQL",
        "state": "Fonctionne" if db_ok else "En panne",
        "ok": db_ok,
        "details": db_detail,
        "note": "Tous les comptes, publications et messages de LineUp sont ici. Offre gratuite : 5 Go de transfert réseau par mois. Le compteur exact se lit sur Neon.",
        "lien": "https://console.neon.tech",
        "bouton": "Ouvrir Neon",
    })

    # 3. Médias Supabase
    conf_media = MediaSettings.objects.order_by("-pk").first()
    media_ok = bool(conf_media and conf_media.access_key_id and conf_media.secret_enc)
    stats = StoredFile.objects.aggregate(n=Count("id"), total=Sum("size"))
    restants = stats.get("n") or 0
    restants_taille = round(float(stats.get("total") or 0) / 1048576.0, 1)
    if media_ok:
        media_detail = "Stockage actif · bucket " + (conf_media.bucket or "lineup-media")
        media_note = ("Photos et vidéos : nouvelles sur Supabase. Il reste " + str(restants) + " ancien(s) fichier(s) dans Neon (" + str(restants_taille) + " Mo) à copier.") if restants else "Tous les médias sont sur Supabase. Rien ne reste dans Neon."
    else:
        media_detail = "Pas encore relié"
        media_note = "Les photos restent dans la base Neon. Ouvrez Stockage pour brancher Supabase."
    services.append({
        "nom": "Photos et vidéos",
        "fournisseur": "Supabase Storage",
        "state": "Fonctionne" if media_ok else "À brancher",
        "ok": media_ok,
        "details": media_detail,
        "note": media_note,
        "lien": "/administration/stockage/",
        "bouton": "Gérer le stockage",
        "lien2": "https://supabase.com/dashboard/project/ssnojgiqnegttxwifykm/storage/buckets/lineup-media",
        "bouton2": "Voir Supabase",
    })

    # 4. E-mails
    mail_conf = None
    mail_ok = False
    try:
        mail_conf = MailSettings.objects.order_by("-pk").first()
        if mail_conf and mail_conf.username and mail_conf.password_enc:
            mail_ok = True
    except Exception:
        pass
    services.append({
        "nom": "E-mails",
        "fournisseur": "Gmail / Brevo · mot de passe oublié et alertes",
        "state": "Fonctionne" if mail_ok else "À brancher",
        "ok": mail_ok,
        "details": ("Adresse d'envoi : " + mail_conf.username) if mail_ok else "Aucune adresse d'envoi configurée",
        "note": "Sert à envoyer le lien de réinitialisation du mot de passe et les alertes de sécurité.",
        "lien": "/administration/emails/",
        "bouton": "Gérer les e-mails",
    })

    # 5. Notifications push
    push_ok = False
    push_detail = "À configurer"
    try:
        from notifications.models import DeviceToken
        from notifications.push import get_push_config
        push_ok = bool(get_push_config())
        appareils = DeviceToken.objects.count()
        push_detail = ("Firebase configuré · " + str(appareils) + " appareil(s) enregistré(s)") if push_ok else "Firebase n'est pas encore configuré"
    except Exception:
        push_detail = "État indisponible"
    services.append({
        "nom": "Notifications push",
        "fournisseur": "Firebase · application Android",
        "state": "Fonctionne" if push_ok else "À brancher",
        "ok": push_ok,
        "details": push_detail,
        "note": "Notifications reçues sur les téléphones Android qui ont installé l'application LineUp.",
        "lien": "/administration/notifications/",
        "bouton": "Gérer les notifications",
    })

    # 6. Sauvegarde
    dernier = None
    try:
        dernier = BackupRecord.objects.order_by("-created_at").first()
    except Exception:
        pass
    backup_ok = bool(dernier)
    services.append({
        "nom": "Sauvegardes",
        "fournisseur": "Sauvegarde automatique de la base",
        "state": "Fonctionne" if backup_ok else "À vérifier",
        "ok": backup_ok,
        "details": ("Dernière sauvegarde : " + timezone.localtime(dernier.created_at).strftime("%d/%m/%Y à %H:%M") + " · " + (dernier.status or "")) if dernier else "Aucune sauvegarde enregistrée",
        "note": "Une copie de la base est faite chaque nuit. Vous pouvez aussi en lancer une à la main.",
        "lien": "/administration/sauvegarde/",
        "bouton": "Voir les sauvegardes",
    })

    # 7. Code source
    services.append({
        "nom": "Code source",
        "fournisseur": "GitHub · dépôt lineup-apercu",
        "state": "Relié",
        "ok": True,
        "details": "Chaque modification envoyée sur GitHub est déployée automatiquement sur Render.",
        "note": "C'est ici que se trouve tout le code de LineUp.",
        "lien": "https://github.com/mamadoukabadiallo666-maker/lineup-apercu",
        "bouton": "Ouvrir GitHub",
    })

    # 8. Domaine et Play Store
    services.append({
        "nom": "Nom de domaine",
        "fournisseur": "lineup.gn",
        "state": "Pas encore branché",
        "ok": False,
        "details": "Le site utilise pour l'instant l'adresse lineup-66lo.onrender.com",
        "note": "La demande de remboursement Yigui (30 000 GNF) est en attente avant de reprendre un domaine.",
        "lien": "",
        "bouton": "",
    })
    services.append({
        "nom": "Play Store",
        "fournisseur": "Google Play · application Android",
        "state": "Pas encore publié",
        "ok": False,
        "details": "L'application s'installe pour l'instant par l'APK direct.",
        "note": "Publication Play Store : frais unique de 25 $, pas encore payé.",
        "lien": "",
        "bouton": "",
    })

    abonnements = [
        {"service": "Render", "offre": "Gratuit", "prix": "0 GNF", "etat": "Actif", "ok": True, "note": "Le site s'endort après 15 min sans visite."},
        {"service": "Neon", "offre": "Gratuit", "prix": "0 GNF", "etat": "Actif", "ok": True, "note": "5 Go de transfert réseau par mois."},
        {"service": "Supabase", "offre": "Gratuit", "prix": "0 GNF", "etat": "Actif", "ok": True, "note": "Stockage des photos et vidéos (1 Go, 50 Mo par fichier)."},
        {"service": "GitHub", "offre": "Gratuit", "prix": "0 GNF", "etat": "Actif", "ok": True, "note": "Code source de LineUp."},
        {"service": "Nom de domaine lineup.gn", "offre": "En attente", "prix": "30 000 GNF", "etat": "Remboursement demandé", "ok": False, "note": "Payé à Yigui ; remboursement en cours, domaine non branché."},
        {"service": "Google Play", "offre": "Non payé", "prix": "25 $ une fois", "etat": "Pas publié", "ok": False, "note": "Frais unique d'inscription développeur."},
    ]
    return render(request, "accounts/admin_connexions.html", {"services": services, "abonnements": abonnements})
