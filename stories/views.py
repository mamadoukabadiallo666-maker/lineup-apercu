from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from accounts.models import Follow
from feed.services import friend_ids_for

from .models import Story, StoryView


def _visible_stories(user):
    queryset = Story.objects.filter(expires_at__gt=timezone.now()).select_related(
        "author", "author__profile"
    )
    if not user.is_authenticated:
        return queryset.filter(audience="public")
    friends = friend_ids_for(user)
    return queryset.filter(
        Q(audience="public") | Q(author=user) | Q(audience="friends", author_id__in=friends)
    )


@login_required
def story_list(request):
    stories = list(_visible_stories(request.user))
    grouped = {}
    for story in stories:
        grouped.setdefault(story.author_id, {"author": story.author, "stories": []})
        grouped[story.author_id]["stories"].append(story)

    seen_ids = set(
        StoryView.objects.filter(viewer=request.user).values_list("story_id", flat=True)
    )
    cards = []
    for item in grouped.values():
        item["stories"].sort(key=lambda s: s.created_at)
        item["all_seen"] = all(s.pk in seen_ids for s in item["stories"])
        cards.append(item)
    cards.sort(key=lambda c: (c["all_seen"], -c["stories"][-1].created_at.timestamp()))
    return render(request, "stories/list.html", {"cards": cards})


@login_required
def story_create(request):
    if request.method == "POST":
        text = (request.POST.get("text") or "").strip()
        media = request.FILES.get("media")
        background = request.POST.get("background") or "#4f8cff"
        if not text and not media:
            flash.error(request, "Ajoutez un texte ou un média.")
            return redirect("story_create")
        kind = "text"
        if media:
            kind = "video" if media.content_type.startswith("video") else "photo"
        story = Story.objects.create(
            author=request.user,
            kind=kind,
            text=text,
            media=media or "",
            background=background,
            audience=request.POST.get("audience", "friends"),
        )
        flash.success(request, "Statut publié pour 24 heures.")
        return redirect("story_detail", pk=story.pk)
    return render(request, "stories/create.html")


def story_detail(request, pk):
    story = get_object_or_404(Story, pk=pk)
    if not story.is_active:
        flash.error(request, "Ce statut a expiré.")
        return redirect("story_list")
    if request.user.is_authenticated:
        StoryView.objects.get_or_create(story=story, viewer=request.user)
    return render(request, "stories/detail.html", {"story": story})


@login_required
def story_viewers(request, pk):
    story = get_object_or_404(Story, pk=pk, author=request.user)
    viewers = story.story_views.select_related("viewer", "viewer__profile")
    return render(request, "stories/viewers.html", {"story": story, "viewers": viewers})
