import re

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import are_friends, blocked_user_ids, is_blocked_between
from chat.models import Conversation, Message, Participant
from config.uploads import validate_upload
from feed.services import friend_ids_for
from notifications.services import notify

from .models import Story, StoryReaction, StoryView

# Fonds dégradés proposés pour les statuts texte (esprit WhatsApp).
TEXT_PALETTE = [
    "#1f7a6c", "#0f6e8c", "#2358a6", "#5a3fb0", "#8e3fa8",
    "#b23f76", "#c0392b", "#c46a1b", "#2f8f3f", "#4a5568",
]
FONT_CSS = {
    "classic": "'Segoe UI', system-ui, Roboto, 'Helvetica Neue', sans-serif",
    "serif": "Georgia, 'Times New Roman', serif",
    "hand": "'Segoe Script', 'Brush Script MT', 'Comic Sans MS', cursive",
    "mono": "'Courier New', ui-monospace, monospace",
}
FONT_LABELS = [
    ("classic", "Classique"), ("serif", "Serif"), ("hand", "Manuscrite"), ("mono", "Machine"),
]
REACTIONS = ["❤️", "😂", "😮", "😢", "🙏", "👍"]
HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def _safe_color(value, fallback="#1f7a6c"):
    return value if value and HEX_RE.fullmatch(value) else fallback


def _darken(hex_color, factor=0.42):
    value = _safe_color(hex_color).lstrip("#")
    r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * factor), int(g * factor), int(b * factor))


def _gradient(hex_color):
    color = _safe_color(hex_color)
    return f"linear-gradient(160deg, {color} 0%, {_darken(color)} 100%)"


def _when(moment):
    """Heure façon WhatsApp : Aujourd'hui à 14:05, Hier à 09:12, 18/12 à 20:30."""
    now = timezone.localtime()
    local = timezone.localtime(moment)
    if local.date() == now.date():
        return f"Aujourd'hui à {local:%H:%M}"
    if (now.date() - local.date()).days == 1:
        return f"Hier à {local:%H:%M}"
    return f"{local:%d/%m} à {local:%H:%M}"


def _visible_stories(user):
    queryset = Story.objects.filter(expires_at__gt=timezone.now()).select_related(
        "author", "author__profile"
    )
    if not user.is_authenticated:
        return queryset.filter(audience="public")
    friends = friend_ids_for(user)
    hidden = blocked_user_ids(user)
    return queryset.filter(
        Q(audience="public") | Q(author=user) | Q(audience="friends", author_id__in=friends)
    ).exclude(author_id__in=hidden)


def _seen_ids(user):
    if not user.is_authenticated:
        return set()
    return set(
        StoryView.objects.filter(viewer=user, story__expires_at__gt=timezone.now())
        .values_list("story_id", flat=True)
    )


def _author_groups(stories, seen, me_id=None):
    """Regroupe les statuts par auteur : récents (non vus) d'abord, puis vus, puis les miens."""
    grouped = {}
    for story in stories:
        grouped.setdefault(story.author_id, []).append(story)
    for items in grouped.values():
        items.sort(key=lambda s: s.created_at)

    def latest(items):
        return items[-1].created_at

    others = [(aid, items) for aid, items in grouped.items() if aid != me_id]
    recent = sorted(
        [pair for pair in others if not all(s.pk in seen for s in pair[1])],
        key=lambda pair: latest(pair[1]), reverse=True,
    )
    viewed = sorted(
        [pair for pair in others if all(s.pk in seen for s in pair[1])],
        key=lambda pair: latest(pair[1]), reverse=True,
    )
    ordered = recent + viewed
    if me_id in grouped:
        ordered.append((me_id, grouped[me_id]))
    return ordered


@login_required
def story_list(request):
    stories = list(_visible_stories(request.user).order_by("created_at"))
    seen = _seen_ids(request.user)
    groups = _author_groups(stories, seen, request.user.pk)

    my_card = None
    recent, viewed = [], []
    for author_id, items in groups:
        first_unseen = next((s for s in items if s.pk not in seen), items[0])
        card = {
            "author": items[0].author,
            "stories": items,
            "count": len(items),
            "when": _when(items[-1].created_at),
            "all_seen": all(s.pk in seen for s in items),
            "start_pk": first_unseen.pk,
            "views": max(s.views_count for s in items),
        }
        if author_id == request.user.pk:
            card["start_pk"] = items[0].pk
            my_card = card
        elif card["all_seen"]:
            viewed.append(card)
        else:
            recent.append(card)

    return render(
        request,
        "stories/list.html",
        {"my_card": my_card, "recent": recent, "viewed": viewed},
    )


@login_required
def story_create(request):
    palette = [{"hex": c, "css": _gradient(c)} for c in TEXT_PALETTE]
    fonts = [{"key": k, "label": label, "css": FONT_CSS[k]} for k, label in FONT_LABELS]
    start_mode = "media" if request.GET.get("type") == "media" else "text"

    if request.method == "POST":
        text = (request.POST.get("text") or "").strip()
        media = request.FILES.get("media")
        background = _safe_color(request.POST.get("background") or "#1f7a6c")
        font = request.POST.get("font") or "classic"
        if font not in FONT_CSS:
            font = "classic"
        if not text and not media:
            flash.error(request, "Ajoutez un texte ou un média.")
            return redirect("story_create")
        kind = "text"
        if media:
            kind = "video" if (media.content_type or "").lower().startswith("video/") else "image"
            try:
                media = validate_upload(media, kind)
            except ValidationError as exc:
                flash.error(request, " ".join(exc.messages))
                return redirect("story_create")
            if kind == "image":
                kind = "photo"
        audience = request.POST.get("audience") or "friends"
        if audience not in ("public", "friends", "private"):
            audience = "friends"
        story = Story.objects.create(
            author=request.user,
            kind=kind,
            text=text,
            media=media or "",
            background=background,
            font=font,
            audience=audience,
        )
        flash.success(request, "Statut publié pour 24 heures.")
        return redirect("story_detail", pk=story.pk)

    return render(
        request,
        "stories/create.html",
        {"palette": palette, "fonts": fonts, "start_mode": start_mode},
    )


def _serialize_story(story, request, seen):
    author = story.author
    profile = author.profile
    user = request.user
    mine = user.is_authenticated and author.pk == user.pk
    reaction_by_user = {}
    reaction_counts = {}
    for reaction in story.reactions.all():
        reaction_by_user[reaction.user_id] = reaction.emoji
        reaction_counts[reaction.emoji] = reaction_counts.get(reaction.emoji, 0) + 1

    viewers = []
    if mine:
        views = story.story_views.select_related("viewer", "viewer__profile").order_by("-created_at")[:80]
        for view in views:
            viewer_profile = view.viewer.profile
            viewers.append({
                "name": viewer_profile.name,
                "initials": viewer_profile.initials,
                "avatar": viewer_profile.avatar.url if viewer_profile.avatar else "",
                "when": _when(view.created_at),
                "emoji": reaction_by_user.get(view.viewer_id, ""),
                "url": reverse("profile", args=[view.viewer.username]),
            })

    return {
        "id": story.pk,
        "author": profile.name,
        "username": author.username,
        "initials": profile.initials,
        "avatar": profile.avatar.url if profile.avatar else "",
        "mine": mine,
        "kind": story.kind,
        "text": story.text,
        "media": story.media.url if story.media else "",
        "bg": _gradient(story.background),
        "font": FONT_CSS.get(story.font, FONT_CSS["classic"]),
        "when": _when(story.created_at),
        "views": story.story_views.count(),
        "viewers": viewers,
        "reactions": reaction_counts,
        "seen": (story.pk in seen) or mine,
        "seenUrl": reverse("story_seen", args=[story.pk]),
        "reactUrl": reverse("story_react", args=[story.pk]),
        "replyUrl": reverse("story_reply", args=[story.pk]),
        "deleteUrl": reverse("story_delete", args=[story.pk]),
    }


@login_required
def story_detail(request, pk):
    stories = list(_visible_stories(request.user).order_by("created_at"))
    story = next((s for s in stories if s.pk == pk), None)
    if story is None:
        flash.error(request, "Ce statut est introuvable ou a expiré.")
        return redirect("story_list" if request.user.is_authenticated else "login")

    seen = _seen_ids(request.user)
    me_id = request.user.pk if request.user.is_authenticated else None
    groups = _author_groups(stories, seen, me_id)
    items = []
    start = 0
    for _author_id, group in groups:
        for entry in group:
            if entry.pk == pk:
                start = len(items)
            items.append(_serialize_story(entry, request, seen))

    if request.user.is_authenticated and story.author_id != request.user.pk:
        StoryView.objects.get_or_create(story=story, viewer=request.user)

    viewer_data = {
        "items": items,
        "start": start,
        "me": request.user.username if request.user.is_authenticated else "",
        "home": reverse("story_list"),
        "reactions": REACTIONS,
    }
    return render(
        request,
        "stories/detail.html",
        {"story": story, "viewer_data": viewer_data},
    )


@login_required
@require_POST
def story_seen(request, pk):
    story = get_object_or_404(_visible_stories(request.user), pk=pk)
    if story.author_id != request.user.pk:
        StoryView.objects.get_or_create(story=story, viewer=request.user)
    return JsonResponse({"ok": True, "views": story.story_views.count()})


@login_required
@require_POST
def story_react(request, pk):
    story = get_object_or_404(_visible_stories(request.user), pk=pk)
    if story.author_id == request.user.pk:
        return JsonResponse({"ok": False, "error": "Impossible de réagir à votre propre statut."}, status=400)
    emoji = (request.POST.get("emoji") or "").strip()[:8]
    if emoji not in REACTIONS:
        return JsonResponse({"ok": False, "error": "Réaction non reconnue."}, status=400)
    _reaction, created = StoryReaction.objects.update_or_create(
        story=story, user=request.user, defaults={"emoji": emoji}
    )
    if created:
        notify(
            story.author, request.user, "like",
            f"{request.user.profile.name} a réagi {emoji} à votre statut.",
            reverse("story_detail", args=[story.pk]),
        )
    summary = {}
    for reaction in story.reactions.all():
        summary[reaction.emoji] = summary.get(reaction.emoji, 0) + 1
    return JsonResponse({"ok": True, "emoji": emoji, "reactions": summary})


@login_required
@require_POST
def story_reply(request, pk):
    story = get_object_or_404(_visible_stories(request.user), pk=pk)
    author = story.author
    body = (request.POST.get("body") or "").strip()[:1000]
    if author.pk == request.user.pk:
        return JsonResponse({"ok": False, "error": "Impossible de répondre à votre propre statut."}, status=400)
    if is_blocked_between(request.user, author):
        return JsonResponse({"ok": False, "error": "Réponse impossible : l'un de vous a bloqué l'autre."}, status=403)
    if not are_friends(request.user, author):
        return JsonResponse(
            {"ok": False, "error": f"Vous devez être amis avec {author.profile.name} pour répondre. Envoyez-lui une demande d'ami."},
            status=403,
        )
    if not body:
        return JsonResponse({"ok": False, "error": "Message vide."}, status=400)

    conversation = (
        Conversation.objects.filter(kind="private", participants__user=request.user)
        .filter(participants__user=author)
        .first()
    )
    if conversation is None:
        conversation = Conversation.objects.create(kind="private", created_by=request.user)
        Participant.objects.create(conversation=conversation, user=request.user, role="admin")
        Participant.objects.create(conversation=conversation, user=author, role="member")

    excerpt = (story.text or {"photo": "Photo", "video": "Vidéo"}.get(story.kind, "Statut")).strip()
    excerpt = excerpt.replace("\n", " ")[:60]
    message = Message.objects.create(
        conversation=conversation,
        author=request.user,
        body=f"↩︎ Réponse au statut « {excerpt} »\n{body}",
    )
    Conversation.objects.filter(pk=conversation.pk).update(last_message_at=message.created_at)
    Participant.objects.filter(conversation=conversation, user=request.user).update(
        typing_at=None, last_read_at=message.created_at
    )
    notify(
        author, request.user, "message",
        f"{request.user.profile.name} a répondu à votre statut : {body[:60]}",
        reverse("conversation", args=[conversation.pk]),
    )
    return JsonResponse({"ok": True, "url": reverse("conversation", args=[conversation.pk])})


@login_required
@require_POST
def story_delete(request, pk):
    story = get_object_or_404(Story, pk=pk, author=request.user)
    story.delete()
    return JsonResponse({"ok": True, "redirect": reverse("story_list")})


@login_required
def story_viewers(request, pk):
    story = get_object_or_404(Story, pk=pk, author=request.user)
    reactions = {r.user_id: r.emoji for r in story.reactions.all()}
    views = list(
        story.story_views.select_related("viewer", "viewer__profile").order_by("-created_at")
    )
    rows = [
        {"viewer": view.viewer, "when": _when(view.created_at), "emoji": reactions.get(view.viewer_id, "")}
        for view in views
    ]
    return render(
        request,
        "stories/viewers.html",
        {"story": story, "rows": rows, "count": len(rows)},
    )
