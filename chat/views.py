from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import are_friends
from notifications.services import notify, notify_many

from .forms import GroupForm
from .models import Conversation, Message, MessageReaction, Participant


def _membership_or_404(conversation, user):
    participant = conversation.participants.filter(user=user).first()
    if participant is None:
        from django.http import Http404

        raise Http404("Vous ne faites pas partie de cette discussion.")
    return participant


@login_required
def inbox(request):
    conversations = (
        Conversation.objects.filter(participants__user=request.user)
        .distinct()
        .prefetch_related("members__profile")
    )
    items = []
    for conversation in conversations:
        items.append(
            {
                "conversation": conversation,
                "title": conversation.title_for(request.user),
                "last": conversation.last_message(),
                "unread": conversation.unread_for(request.user),
                "avatar": conversation.avatar_source(request.user),
            }
        )
    items.sort(
        key=lambda item: item["conversation"].last_message_at, reverse=True
    )
    return render(request, "chat/inbox.html", {"items": items})


@login_required
def start_private(request, username):
    other = get_object_or_404(User, username=username)
    if other == request.user:
        return redirect("inbox")
    if not are_friends(request.user, other):
        flash.warning(
            request,
            f"Vous devez être ami avec {other.profile.name} pour discuter. "
            "Envoyez-lui une demande d'ami depuis son profil.",
        )
        return redirect("profile", username=other.username)

    conversation = (
        Conversation.objects.filter(kind="private", participants__user=request.user)
        .filter(participants__user=other)
        .first()
    )
    if conversation is None:
        conversation = Conversation.objects.create(kind="private", created_by=request.user)
        Participant.objects.create(conversation=conversation, user=request.user, role="admin")
        Participant.objects.create(conversation=conversation, user=other, role="member")
    return redirect("conversation", pk=conversation.pk)


@login_required
def create_group(request):
    form = GroupForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        conversation = Conversation.objects.create(
            kind="group",
            title=form.cleaned_data["title"],
            avatar=form.cleaned_data.get("avatar") or "",
            created_by=request.user,
        )
        Participant.objects.create(conversation=conversation, user=request.user, role="admin")

        members = []
        for username in form.cleaned_data["members"]:
            user = User.objects.filter(username__iexact=username).first()
            if user and user != request.user:
                Participant.objects.get_or_create(
                    conversation=conversation, user=user, defaults={"role": "member"}
                )
                members.append(user)

        if members:
            notify_many(
                members,
                request.user,
                "system",
                f"{request.user.profile.name} vous a ajouté au groupe « {conversation.title} ».",
                reverse("conversation", args=[conversation.pk]),
            )
        flash.success(request, "Groupe créé.")
        return redirect("conversation", pk=conversation.pk)
    return render(request, "chat/group_form.html", {"form": form})


@login_required
def conversation(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    participant = _membership_or_404(conversation, request.user)

    queryset = conversation.messages.select_related(
        "author", "author__profile", "reply_to", "reply_to__author"
    ).prefetch_related("reactions")
    messages_list = list(queryset.order_by("-created_at")[:60])
    messages_list.reverse()

    Participant.objects.filter(pk=participant.pk).update(last_read_at=timezone.now())

    context = {
        "conversation": conversation,
        "title": conversation.title_for(request.user),
        "messages_list": messages_list,
        "participant": participant,
        "members": conversation.participants.select_related("user", "user__profile"),
        "pinned": conversation.messages.filter(pinned=True).last(),
    }
    return render(request, "chat/conversation.html", context)


def _serialize(message, user):
    return {
        "id": message.pk,
        "author": message.author.profile.name,
        "author_id": message.author.pk,
        "mine": message.author_id == user.pk,
        "body": message.body,
        "attachment": message.attachment.url if message.attachment else "",
        "reply_to": message.reply_to.body[:80] if message.reply_to else "",
        "created_at": timezone.localtime(message.created_at).strftime("%H:%M"),
    }


@login_required
@require_POST
def send_message(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    _membership_or_404(conversation, request.user)

    body = (request.POST.get("body") or "").strip()
    attachment = request.FILES.get("attachment")
    reply_to = None
    if request.POST.get("reply_to"):
        reply_to = conversation.messages.filter(pk=request.POST["reply_to"]).first()

    if not body and not attachment:
        return JsonResponse({"ok": False, "error": "Message vide."}, status=400)

    message = Message.objects.create(
        conversation=conversation,
        author=request.user,
        body=body,
        attachment=attachment or "",
        reply_to=reply_to,
    )
    Conversation.objects.filter(pk=conversation.pk).update(last_message_at=message.created_at)

    others = conversation.members.exclude(pk=request.user.pk)
    notify_many(
        others,
        request.user,
        "message",
        f"{request.user.profile.name} : {body[:60] or 'pièce jointe'}",
        reverse("conversation", args=[conversation.pk]),
    )

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": _serialize(message, request.user)})
    return redirect("conversation", pk=conversation.pk)


@login_required
def poll_messages(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    _membership_or_404(conversation, request.user)
    try:
        after = int(request.GET.get("after", 0))
    except (TypeError, ValueError):
        after = 0
    new_messages = conversation.messages.filter(pk__gt=after).select_related(
        "author", "author__profile", "reply_to"
    )[:50]
    return JsonResponse(
        {"messages": [_serialize(message, request.user) for message in new_messages]}
    )


@login_required
@require_POST
def react_message(request, pk):
    message = get_object_or_404(Message, pk=pk)
    _membership_or_404(message.conversation, request.user)
    emoji = request.POST.get("emoji", "👍")[:8]
    reaction, created = MessageReaction.objects.get_or_create(
        message=message, user=request.user, defaults={"emoji": emoji}
    )
    if not created:
        if reaction.emoji == emoji:
            reaction.delete()
        else:
            reaction.emoji = emoji
            reaction.save(update_fields=["emoji"])
    return redirect("conversation", pk=message.conversation_id)


@login_required
@require_POST
def toggle_pin(request, pk):
    message = get_object_or_404(Message, pk=pk)
    participant = _membership_or_404(message.conversation, request.user)
    if not participant.is_admin:
        return redirect("conversation", pk=message.conversation_id)
    Message.objects.filter(conversation=message.conversation, pinned=True).update(pinned=False)
    message.pinned = not message.pinned
    message.save(update_fields=["pinned"])
    return redirect("conversation", pk=message.conversation_id)


@login_required
@require_POST
def add_member(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    participant = _membership_or_404(conversation, request.user)
    if not participant.is_admin or conversation.kind != "group":
        return redirect("conversation", pk=conversation.pk)

    username = (request.POST.get("username") or "").strip().lstrip("@")
    user = User.objects.filter(username__iexact=username).first()
    if user:
        Participant.objects.get_or_create(
            conversation=conversation, user=user, defaults={"role": "member"}
        )
        notify(
            user,
            request.user,
            "system",
            f"Vous avez été ajouté au groupe « {conversation.title} ».",
            reverse("conversation", args=[conversation.pk]),
        )
        flash.success(request, f"{user.profile.name} a été ajouté.")
    else:
        flash.error(request, "Utilisateur introuvable.")
    return redirect("conversation", pk=conversation.pk)
