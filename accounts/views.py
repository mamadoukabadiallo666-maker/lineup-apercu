from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from notifications.services import notify

from .forms import ProfileForm, SignUpForm
from .models import Follow, are_friends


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
    context = {
        "account": account,
        "account_profile": account.profile,
        "posts": posts,
        "posts_count": posts.count(),
        "followers_count": account.followers.count(),
        "following_count": account.following.count(),
        "friend_count": account.profile.friends().count(),
        "is_me": request.user == account,
        "am_i_following": request.user.is_authenticated
        and Follow.objects.filter(follower=request.user, following=account).exists(),
        "are_friends": are_friends(request.user, account),
        "is_followed_by": request.user.is_authenticated
        and Follow.objects.filter(follower=account, following=request.user).exists(),
    }
    return render(request, "accounts/profile.html", context)


@login_required
@require_POST
def toggle_follow(request, username):
    target = get_object_or_404(User, username=username)
    if target == request.user:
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
            f"{request.user.profile.name} s'est abonné à votre profil.",
            reverse("profile", args=[request.user.username]),
        )
    return redirect(request.POST.get("next") or reverse("profile", args=[username]))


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
    following_ids = Follow.objects.filter(follower=request.user).values_list(
        "following_id", flat=True
    )
    people_list = (
        User.objects.exclude(pk=request.user.pk)
        .exclude(pk__in=following_ids)
        .select_related("profile")
        .annotate(nb_followers=Count("followers"))
        .order_by("-nb_followers")[:30]
    )
    return render(request, "accounts/people.html", {"people": people_list})
