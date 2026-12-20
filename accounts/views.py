import hashlib
import hmac

from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LoginView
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
            form = self.get_form()
            form.add_error(None, "Trop de tentatives. Réessayez dans 15 minutes.")
            return self.render_to_response(self.get_context_data(form=form))
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        cache.delete(self._key())
        return super().form_valid(form)

    def form_invalid(self, form):
        key = self._key()
        try:
            cache.set(key, cache.get(key, 0) + 1, self.LOCK_SECONDS)
        except Exception:
            pass
        return super().form_invalid(form)


def signup(request):
    if request.user.is_authenticated:
        return redirect("home")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Bienvenue sur LineUp.")
        return redirect("inbox")
    return render(request, "accounts/signup.html", {"form": form})


def profile(request, username):
    account = get_object_or_404(
        User.objects.select_related("profile"), username=username
    )
    from feed.services import visible_posts_for

    posts = visible_posts_for(request.user).filter(author=account)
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
    video_posts = posts.exclude(video="").exclude(video__isnull=True)
    reels = Reel.objects.filter(author=account).order_by("-created_at")
    friends_list = account.profile.friends().order_by("profile__display_name", "username")
    context = {
        "account": account,
        "account_profile": account.profile,
        "posts": posts,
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
@require_POST
def appearance_settings(request):
    theme = (request.POST.get("theme") or "").strip()
    if theme not in ("dark", "light"):
        theme = "dark"
    Profile.objects.filter(user=request.user).update(theme=theme)
    messages.success(
        request,
        "Thème clair activé." if theme == "light" else "Thème sombre activé.",
    )
    return redirect("settings_hub")


@login_required
def presence_ping(request):
    Profile.objects.filter(user=request.user).update(last_seen=timezone.now())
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
    from .models import friend_ids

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
    others = (
        User.objects.exclude(pk=request.user.pk)
        .exclude(pk__in=hidden)
        .select_related("profile")
        .annotate(nb_followers=Count("followers"))
        .order_by("-nb_followers")[:40]
    )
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
            {"person": person, "state": state, "pending_id": received.get(person.pk, 0)}
        )
    return render(
        request,
        "accounts/people.html",
        {"items": items, "pending_count": len(received)},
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
