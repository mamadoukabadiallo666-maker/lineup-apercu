import json
from datetime import timedelta

from django.contrib import messages as flash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.models import Profile, are_friends, blocked_user_ids, friend_ids, is_blocked_between
from config.uploads import validate_upload, validate_upload_chiffre
from notifications.services import notify, notify_many

from .chiffrement import apercu as apercu_message, enregistrer_cle, est_chiffre, lire_cle, enregistrer_secours, lire_secours
from .forms import GroupForm
from .models import (
    Call,
    Conversation,
    GroupCall,
    GroupCallInvite,
    GroupCallMember,
    GroupCallSignal,
    Message,
    MessageReaction,
    Participant,
)


def _membership_or_404(conversation, user):
    participant = conversation.participants.filter(user=user).first()
    if participant is None:
        from django.http import Http404

        raise Http404("Vous ne faites pas partie de cette discussion.")
    return participant


def _finalize_stale_calls(user):
    """Marque comme manqués les appels restés en sonnerie sans réponse (75 s)."""
    now = timezone.now()
    cutoff = now - timedelta(seconds=75)
    stale = list(
        Call.objects.filter(
            callee=user, status="ringing", created_at__lt=cutoff
        ).select_related("caller__profile")
    )
    for call in stale:
        call.status = "missed"
        call.ended_at = now
        call.save(update_fields=["status", "ended_at"])
        try:
            notify(
                user,
                call.caller,
                "system",
                f"Appel manqué de {call.caller.profile.name}.",
                reverse("conversation", args=[call.conversation_id]),
            )
        except Exception:
            pass


def _recent_call_entries(user, conversation=None, limit=15):
    queryset = Call.objects.filter(Q(caller=user) | Q(callee=user)).select_related(
        "caller__profile", "callee__profile"
    )
    if conversation is not None:
        queryset = queryset.filter(conversation=conversation)
    entries = []
    for call in queryset[:limit]:
        incoming = call.callee_id == user.pk
        other = call.caller if incoming else call.callee
        missed = (
            incoming
            and call.accepted_at is None
            and call.status in ("missed", "declined", "ended")
        )
        if missed:
            label = "Appel manqué"
        elif call.status == "declined":
            label = "Appel refusé"
        elif call.accepted_at or call.status == "accepted":
            label = "Appel accepté"
        elif call.status == "ringing":
            label = "Appel entrant…" if incoming else "Appel en cours…"
        elif call.status == "missed":
            label = "Appel annulé"
        else:
            label = "Appel sortant"
        entries.append(
            {
                "call": call,
                "other": other,
                "incoming": incoming,
                "missed": missed,
                "label": label,
            }
        )
    return entries


@login_required
def inbox(request):
    conversations = (
        Conversation.objects.filter(participants__user=request.user)
        .distinct()
        .prefetch_related("members__profile")
    )
    hidden = blocked_user_ids(request.user)
    items = []
    for conversation in conversations:
        if conversation.kind == "private" and any(
            member.pk in hidden for member in conversation.members.all()
        ):
            continue
        other_online = False
        if conversation.kind == "private":
            other_online = any(
                member.pk != request.user.pk
                and getattr(getattr(member, "profile", None), "is_online", False)
                for member in conversation.members.all()
            )
        items.append(
            {
                "conversation": conversation,
                "title": conversation.title_for(request.user),
                "last": conversation.last_message(),
                "unread": conversation.unread_for(request.user),
                "avatar": conversation.avatar_source(request.user),
                "online": other_online,
            }
        )
    items.sort(
        key=lambda item: item["conversation"].last_message_at, reverse=True
    )
    _finalize_stale_calls(request.user)
    recent_calls = _recent_call_entries(request.user, limit=15)
    cutoff = timezone.now() - timedelta(minutes=2)
    online_friends = list(
        Profile.objects.filter(
            user_id__in=friend_ids(request.user), last_seen__gte=cutoff
        )
        .exclude(user_id__in=hidden)
        .select_related("user")
        .order_by("-last_seen")[:20]
    )
    return render(
        request,
        "chat/inbox.html",
        {
            "items": items,
            "recent_calls": recent_calls,
            "online_friends": online_friends,
        },
    )


@login_required
def groups_home(request):
    conversations = (
        Conversation.objects.filter(kind="group", participants__user=request.user)
        .distinct()
        .prefetch_related("members__profile", "participants")
    )
    items = []
    for group in conversations:
        items.append({
            "group": group,
            "last": group.last_message(),
            "unread": group.unread_for(request.user),
            "members_count": group.participants.count(),
        })
    items.sort(key=lambda item: item["group"].last_message_at, reverse=True)
    return render(request, "chat/groups.html", {"items": items})


@login_required
def start_private(request, username):
    other = get_object_or_404(User, username=username)
    if other == request.user:
        return redirect("inbox")
    if is_blocked_between(request.user, other):
        flash.warning(request, "Cette discussion est indisponible : l'un de vous a bloqué l'autre.")
        return redirect("profile", username=other.username)
    if not are_friends(request.user, other):
        flash.warning(
            request,
            f"Vous devez être amis avec {other.profile.name} pour discuter. "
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
            description=form.cleaned_data.get("description", ""),
            created_by=request.user,
        )
        Participant.objects.create(conversation=conversation, user=request.user, role="admin")
        conversation.ensure_invite_code()
        _system_message(
            conversation,
            request.user,
            f"{request.user.profile.name} a créé le groupe « {conversation.title} ».",
        )

        members = []
        chosen = list(form.cleaned_data["members"]) + [
            name.strip().lstrip("@")
            for name in request.POST.getlist("member")
            if name.strip()
        ]
        for username in chosen:
            user = User.objects.filter(username__iexact=username).first()
            if user and user != request.user and not is_blocked_between(request.user, user):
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
    friends = (
        User.objects.filter(pk__in=friend_ids(request.user))
        .select_related("profile")
        .order_by("profile__display_name")
    )
    return render(request, "chat/group_form.html", {"form": form, "friends": friends})


@login_required
def conversation(request, pk):
    # Adresse versionnée : force le téléphone à recharger la dernière page de discussion.
    if request.method == "GET" and request.GET.get("v") != "12":
        params = request.GET.copy()
        params["v"] = "12"
        return redirect(f"{reverse('conversation', args=[pk])}?{params.urlencode()}")
    conversation = get_object_or_404(Conversation, pk=pk)
    participant = _membership_or_404(conversation, request.user)

    queryset = conversation.messages.select_related(
        "author", "author__profile", "reply_to", "reply_to__author"
    ).prefetch_related("reactions")
    messages_list = list(queryset.order_by("-created_at")[:60])
    messages_list.reverse()

    if conversation.kind == "private":
        other = conversation.members.exclude(pk=request.user.pk).first()
        if other and is_blocked_between(request.user, other):
            flash.warning(request, "Cette discussion est indisponible : l'un de vous a bloqué l'autre.")
            return redirect("inbox")

    now = timezone.now()
    Participant.objects.filter(pk=participant.pk).update(last_read_at=now, typing_at=None)
    participant.last_read_at = now

    others = list(
        conversation.participants.exclude(user=request.user).select_related("user__profile")
    )
    for message in messages_list:
        message.is_read = False
    if conversation.kind == "private":
        peer_read = others[0].last_read_at if others else None
        for message in messages_list:
            message.is_read = bool(
                message.author_id == request.user.pk
                and peer_read is not None
                and message.created_at <= peer_read
            )
    else:
        reads = [p.last_read_at for p in others]
        if reads and all(value is not None for value in reads):
            for message in messages_list:
                if message.author_id == request.user.pk:
                    message.is_read = all(value >= message.created_at for value in reads)

    typing_names = [
        p.user.profile.name
        for p in others
        if p.typing_at and p.typing_at >= now - timedelta(seconds=6)
    ]

    context = {
        "conversation": conversation,
        "active_group_call": _active_group_call(conversation, now),
        "title": conversation.title_for(request.user),
        "messages_list": messages_list,
        "participant": participant,
        "can_send": conversation.kind != "group"
        or participant.is_admin
        or conversation.who_can_send == "all",
        "can_add": participant.is_admin or conversation.who_can_add == "all",
        "typing_names": typing_names,
        "members": conversation.participants.select_related("user", "user__profile"),
        "pinned": conversation.messages.filter(pinned=True).last(),
        "call_peer": (
            conversation.members.exclude(pk=request.user.pk).select_related("profile").first()
            if conversation.kind == "private"
            else None
        ),
        "call_history": _recent_call_entries(
            request.user, conversation=conversation, limit=6
        ),
    }
    return render(request, "chat/conversation.html", context)


def _serialize(message, user, read=False):
    return {
        "id": message.pk,
        "author": message.author.profile.name,
        "author_id": message.author.pk,
        "mine": message.author_id == user.pk,
        "body": message.body,
        "kind": message.kind,
        "attachment": message.attachment.url if message.attachment else "",
        "reply_to": apercu_message(message.reply_to.body, 80) if message.reply_to else "",
        "created_at": timezone.localtime(message.created_at).strftime("%H:%M"),
        "created_iso": message.created_at.isoformat(),
        "read": bool(read),
    }


@login_required
@require_POST
def send_message(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    _membership_or_404(conversation, request.user)
    if conversation.kind == "group" and conversation.who_can_send == "admin":
        membership = conversation.participants.filter(user=request.user).first()
        if membership is None or not membership.is_admin:
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse(
                    {"ok": False, "error": "Ce groupe accepte uniquement les messages des administrateurs."},
                    status=403,
                )
            flash.error(request, "Ce groupe accepte uniquement les messages des administrateurs.")
            return redirect("conversation", pk=conversation.pk)
    if conversation.kind == "private":
        other = conversation.members.exclude(pk=request.user.pk).first()
        if other and is_blocked_between(request.user, other):
            return JsonResponse(
                {"ok": False, "error": "Impossible d'envoyer : cette personne est bloquée."},
                status=403,
            )

    body = (request.POST.get("body") or "").strip()
    attachment = request.FILES.get("attachment")
    if attachment:
        ctype = (getattr(attachment, "content_type", "") or "").lower().split(";")[0].strip()
        if ctype.startswith("video/"):
            kind = "video"
        elif ctype.startswith("audio/"):
            kind = "audio"
        elif ctype.startswith("image/"):
            kind = "image"
        else:
            kind = "document"
        try:
            if request.POST.get("chiffre") == "1":
                attachment = validate_upload_chiffre(attachment, kind)
            else:
                attachment = validate_upload(attachment, kind)
        except ValidationError as exc:
            message = " ".join(exc.messages)
            if request.headers.get("x-requested-with") == "XMLHttpRequest":
                return JsonResponse({"ok": False, "error": message}, status=400)
            flash.error(request, message)
            return redirect("conversation", pk=conversation.pk)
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
    Participant.objects.filter(conversation=conversation, user=request.user).update(
        typing_at=None, last_read_at=message.created_at
    )

    muted_ids = set(
        conversation.participants.filter(muted_until__gt=timezone.now()).values_list(
            "user_id", flat=True
        )
    )
    others = conversation.members.exclude(pk=request.user.pk).exclude(pk__in=muted_ids)
    notify_many(
        others,
        request.user,
        "message",
        f"{request.user.profile.name} : {apercu_message(body, 60) or 'pièce jointe'}",
        reverse("conversation", args=[conversation.pk]),
    )

    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "message": _serialize(message, request.user)})
    return redirect("conversation", pk=conversation.pk)


@login_required
def poll_messages(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    participant = _membership_or_404(conversation, request.user)
    now = timezone.now()
    if conversation.kind == "private":
        other = conversation.members.exclude(pk=request.user.pk).first()
        if other and is_blocked_between(request.user, other):
            return JsonResponse({"messages": [], "blocked": True, "typing_names": [], "active_call": None})
    try:
        after = int(request.GET.get("after", 0))
    except (TypeError, ValueError):
        after = 0
    Participant.objects.filter(pk=participant.pk).update(last_read_at=now)
    others = list(
        conversation.participants.exclude(user=request.user).select_related("user__profile")
    )
    typing_names = [
        p.user.profile.name
        for p in others
        if p.typing_at and p.typing_at >= now - timedelta(seconds=6)
    ]
    if conversation.kind == "private":
        peer_read_iso = (
            others[0].last_read_at.isoformat()
            if others and others[0].last_read_at
            else ""
        )
    else:
        reads = [p.last_read_at for p in others]
        peer_read_iso = min(reads).isoformat() if reads and all(reads) else ""
    new_messages = conversation.messages.filter(pk__gt=after).select_related(
        "author", "author__profile", "reply_to"
    )[:50]
    active_call = None
    salle_active = _active_group_call(conversation, now)
    if salle_active is not None:
        active_call = {
            "room": salle_active.room,
            "kind": salle_active.kind,
            "started_by": salle_active.started_by.profile.name,
            "url": reverse("group_call_room", args=[salle_active.room]),
        }
    return JsonResponse(
        {
            "messages": [_serialize(message, request.user) for message in new_messages],
            "peer_read_iso": peer_read_iso,
            "typing_names": typing_names,
            "active_call": active_call,
        }
    )


@login_required
@require_POST
def typing_ping(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    participant = _membership_or_404(conversation, request.user)
    if conversation.kind == "private":
        other = conversation.members.exclude(pk=request.user.pk).first()
        if other and is_blocked_between(request.user, other):
            return JsonResponse({"ok": False}, status=403)
    Participant.objects.filter(pk=participant.pk).update(typing_at=timezone.now())
    return JsonResponse({"ok": True})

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
    if conversation.kind != "group" or not (participant.is_admin or conversation.who_can_add == "all"):
        flash.error(request, "Vous ne pouvez pas ajouter de participant a ce groupe.")
        return redirect("conversation", pk=conversation.pk)

    username = (request.POST.get("username") or "").strip().lstrip("@")
    user = User.objects.filter(username__iexact=username).first()
    if user and is_blocked_between(request.user, user):
        flash.error(request, "Impossible d'ajouter cette personne au groupe.")
        return redirect("conversation", pk=conversation.pk)
    if user:
        _, created = Participant.objects.get_or_create(
            conversation=conversation, user=user, defaults={"role": "member"}
        )
        if created:
            notify(
                user,
                request.user,
                "system",
                f"Vous avez été ajouté au groupe « {conversation.title} ».",
                reverse("conversation", args=[conversation.pk]),
            )
            _system_message(
                conversation,
                request.user,
                f"{request.user.profile.name} a ajouté {user.profile.name}.",
            )
            flash.success(request, f"{user.profile.name} a été ajouté.")
        else:
            flash.info(request, f"{user.profile.name} fait déjà partie du groupe.")
    else:
        flash.error(request, "Utilisateur introuvable.")
    return redirect("conversation", pk=conversation.pk)


def _system_message(conversation, actor, text):
    """Trace système affichée au centre de la conversation, comme sur WhatsApp."""
    try:
        message = Message.objects.create(
            conversation=conversation, author=actor, body=text[:4000], kind="system"
        )
        Conversation.objects.filter(pk=conversation.pk).update(
            last_message_at=message.created_at
        )
    except Exception:
        pass


def _notify_group(conversation, actor, text):
    """Trace le changement dans la discussion et prévient les participants non muets."""
    _system_message(conversation, actor, text)
    now = timezone.now()
    memberships = list(
        conversation.participants.select_related("user").exclude(user=actor)
    )
    targets = [
        item.user
        for item in memberships
        if not (item.muted_until and item.muted_until > now)
    ]
    if not targets:
        return
    try:
        notify_many(
            targets,
            actor,
            "system",
            text,
            reverse("conversation", args=[conversation.pk]),
        )
    except Exception:
        pass


def _active_group_call(conversation, now=None):
    """Appel de groupe réellement en cours dans cette discussion, sinon None."""
    if conversation.kind != "group":
        return None
    now = now or timezone.now()
    candidates = GroupCall.objects.filter(
        conversation=conversation,
        status="active",
        created_at__gte=now - timedelta(hours=2),
    ).order_by("-created_at")
    for salle in candidates:
        recent = now - timedelta(seconds=20)
        live = salle.members.filter(left_at__isnull=True, last_seen__gte=recent).exists()
        if live or salle.created_at >= recent:
            return salle
        salle.status = "ended"
        salle.ended_at = now
        salle.save(update_fields=["status", "ended_at"])
    return None


@login_required
def group_call(request, pk):
    """Lance un appel audio ou vidéo pour tout le groupe, ou appelle un membre."""
    conversation = get_object_or_404(Conversation, pk=pk, kind="group")
    _membership_or_404(conversation, request.user)
    kind = "video" if (request.GET.get("kind") or "").lower() == "video" else "audio"
    try:
        target_id = int(request.GET.get("to") or 0)
    except (TypeError, ValueError):
        target_id = 0
    if target_id:
        target = (
            conversation.members.exclude(pk=request.user.pk).filter(pk=target_id).first()
        )
        if target is None or is_blocked_between(request.user, target):
            flash.warning(request, "Choisissez le participant à appeler.")
            return redirect("group_info", pk=conversation.pk)
        private = (
            Conversation.objects.filter(kind="private", participants__user=request.user)
            .filter(participants__user=target)
            .first()
        )
        if private is None:
            private = Conversation.objects.create(kind="private", created_by=request.user)
            Participant.objects.create(
                conversation=private, user=request.user, role="admin"
            )
            Participant.objects.create(conversation=private, user=target, role="member")
        lien = f"{reverse('conversation', args=[private.pk])}?appel={kind}"
        return redirect(lien)

    import secrets

    now = timezone.now()
    GroupCall.objects.filter(
        conversation=conversation,
        status="active",
        created_at__lt=now - timedelta(hours=2),
    ).update(status="ended", ended_at=now)
    if request.GET.get("new") == "1":
        GroupCall.objects.filter(conversation=conversation, status="active").update(
            status="ended", ended_at=now
        )
    salle = _active_group_call(conversation, now)
    if salle is None:
        salle = GroupCall.objects.create(
            conversation=conversation,
            started_by=request.user,
            kind=kind,
            room="LineUp-G" + str(conversation.pk) + "-" + secrets.token_hex(6),
        )
        libelle = "vidéo" if kind == "video" else "audio"
        membres = list(
            conversation.participants.select_related("user__profile").exclude(user=request.user)
        )
        for membership in membres:
            membre = membership.user
            GroupCallInvite.objects.get_or_create(call=salle, user=membre)
            try:
                notify(
                    membre,
                    request.user,
                    "call",
                    request.user.profile.name + " lance un appel " + libelle + " de groupe · " + conversation.title_for(membre),
                    reverse("group_call_room", args=[salle.room]),
                )
            except Exception:
                pass
        try:
            _system_message(
                conversation,
                request.user,
                request.user.profile.name + " a lancé un appel " + libelle + " de groupe.",
            )
        except Exception:
            pass
    return redirect("group_call_room", room=salle.room)


@login_required
def group_call_room(request, room):
    """Salle d'appel de groupe LineUp : audio et vidéo directs entre membres."""
    salle = get_object_or_404(
        GroupCall.objects.select_related("conversation", "started_by"), room=room
    )
    _membership_or_404(salle.conversation, request.user)
    if salle.status == "active":
        now = timezone.now()
        GroupCallMember.objects.filter(
            call=salle, user=request.user, left_at__isnull=True
        ).update(left_at=now)
        GroupCallSignal.objects.filter(call=salle, recipient=request.user).delete()
        GroupCallSignal.objects.filter(call=salle, sender=request.user).delete()
        GroupCallMember.objects.create(call=salle, user=request.user)
        GroupCallInvite.objects.filter(call=salle, user=request.user).update(state="accepted")
    return render(
        request,
        "chat/group_room.html",
        {
            "salle": salle,
            "conversation": salle.conversation,
            "titre": salle.conversation.title_for(request.user),
            "est_createur": salle.started_by_id == request.user.pk,
        },
    )


@login_required
def group_call_state(request, room):
    """État de la salle : participants présents et messages WebRTC pour moi."""
    salle = get_object_or_404(
        GroupCall.objects.select_related("conversation", "started_by"), room=room
    )
    _membership_or_404(salle.conversation, request.user)
    now = timezone.now()
    if salle.status == "active" and salle.created_at < now - timedelta(hours=2):
        salle.status = "ended"
        salle.ended_at = now
        salle.save(update_fields=["status", "ended_at"])
    if salle.status != "active":
        return JsonResponse(
            {"ok": True, "status": "ended", "kind": salle.kind, "members": [], "signals": []}
        )
    me = (
        salle.members.filter(user=request.user, left_at__isnull=True)
        .order_by("-id")
        .first()
    )
    if me is not None:
        me.last_seen = now
        fields = ["last_seen"]
        mic = request.GET.get("mic")
        cam = request.GET.get("cam")
        if mic in ("0", "1"):
            me.mic_on = mic == "1"
            fields.append("mic_on")
        if cam in ("0", "1"):
            me.cam_on = cam == "1"
            fields.append("cam_on")
        me.save(update_fields=fields)
    recent = now - timedelta(seconds=15)
    salle.members.filter(left_at__isnull=True, last_seen__lt=recent).update(left_at=now)
    actifs = list(
        salle.members.filter(left_at__isnull=True, last_seen__gte=recent)
        .select_related("user__profile")
        .order_by("id")
    )
    if not actifs and salle.created_at < now - timedelta(seconds=20):
        salle.status = "ended"
        salle.ended_at = now
        salle.save(update_fields=["status", "ended_at"])
        return JsonResponse(
            {"ok": True, "status": "ended", "kind": salle.kind, "members": [], "signals": []}
        )
    try:
        since = int(request.GET.get("since") or 0)
    except (TypeError, ValueError):
        since = 0
    signaux = GroupCallSignal.objects.filter(
        call=salle, recipient=request.user, id__gt=since
    ).order_by("id")[:200]
    sortie_signaux = []
    for signal in signaux:
        try:
            charge = json.loads(signal.payload)
        except (TypeError, ValueError):
            charge = signal.payload
        sortie_signaux.append(
            {
                "id": signal.id,
                "sender_id": signal.sender_id,
                "kind": signal.kind,
                "payload": charge,
            }
        )
    return JsonResponse(
        {
            "ok": True,
            "status": "active",
            "kind": salle.kind,
            "self_member_id": me.pk if me is not None else None,
            "self_user_id": request.user.pk,
            "members": [
                {
                    "id": m.pk,
                    "user_id": m.user_id,
                    "name": m.user.profile.name,
                    "initials": m.user.profile.initials,
                    "mic": m.mic_on,
                    "cam": m.cam_on,
                }
                for m in actifs
            ],
            "signals": sortie_signaux,
        }
    )


@login_required
@require_POST
def group_call_signal(request, room):
    """Transmet une offre, une réponse ou un candidat ICE à un autre membre."""
    salle = get_object_or_404(GroupCall.objects.select_related("conversation"), room=room)
    _membership_or_404(salle.conversation, request.user)
    if salle.status != "active":
        return JsonResponse({"ok": False, "error": "Appel terminé."}, status=409)
    data = _call_payload(request)
    try:
        recipient_id = int(data.get("recipient") or 0)
    except (TypeError, ValueError):
        recipient_id = 0
    kind = str(data.get("kind") or "")
    charge = data.get("payload")
    if recipient_id <= 0 or recipient_id == request.user.pk or kind not in ("offer", "answer", "ice") or charge is None:
        return JsonResponse({"ok": False, "error": "Signal invalide."}, status=400)
    now = timezone.now()
    recent = now - timedelta(seconds=20)
    if not salle.members.filter(user_id=recipient_id, left_at__isnull=True, last_seen__gte=recent).exists():
        return JsonResponse({"ok": False, "error": "Participant indisponible."}, status=409)
    salle.members.filter(user=request.user, left_at__isnull=True).update(last_seen=now)
    if kind in ("offer", "answer"):
        if not isinstance(charge, str) or not charge.strip():
            return JsonResponse({"ok": False, "error": "Description vide."}, status=400)
        stored = json.dumps(_clean_sdp(charge))
    else:
        stored = json.dumps(charge)
    GroupCallSignal.objects.create(
        call=salle,
        sender=request.user,
        recipient_id=recipient_id,
        kind=kind,
        payload=stored,
    )
    GroupCallSignal.objects.filter(call=salle, created_at__lt=now - timedelta(minutes=10)).delete()
    return JsonResponse({"ok": True})


@login_required
@require_POST
def group_call_leave(request, room):
    """Un participant quitte l'appel ; la salle se termine si elle est vide."""
    salle = get_object_or_404(GroupCall.objects.select_related("conversation"), room=room)
    _membership_or_404(salle.conversation, request.user)
    now = timezone.now()
    salle.members.filter(user=request.user, left_at__isnull=True).update(left_at=now)
    if salle.status == "active":
        reste = salle.members.filter(
            left_at__isnull=True, last_seen__gte=now - timedelta(seconds=20)
        ).exists()
        if not reste:
            salle.status = "ended"
            salle.ended_at = now
            salle.save(update_fields=["status", "ended_at"])
    return JsonResponse({"ok": True})


@login_required
@require_POST
def group_call_decline(request, room):
    """Refuse l'invitation sonore à un appel de groupe."""
    salle = get_object_or_404(GroupCall, room=room)
    _membership_or_404(salle.conversation, request.user)
    GroupCallInvite.objects.filter(call=salle, user=request.user).update(state="declined")
    return JsonResponse({"ok": True})


@login_required
def group_call_incoming(request):
    """Dernier appel de groupe qui sonne pour moi (invitation non répondue)."""
    now = timezone.now()
    caches = blocked_user_ids(request.user)
    invitations = (
        GroupCallInvite.objects.filter(
            user=request.user,
            state="invited",
            call__status="active",
            call__created_at__gte=now - timedelta(seconds=60),
        )
        .select_related("call__conversation", "call__started_by__profile")
        .order_by("-call__created_at")
    )
    for invitation in invitations:
        salle = invitation.call
        if salle.started_by_id in caches:
            continue
        if not salle.conversation.participants.filter(user=request.user).exists():
            continue
        return JsonResponse(
            {
                "call": {
                    "room": salle.room,
                    "kind": salle.kind,
                    "caller_name": salle.started_by.profile.name,
                    "group": salle.conversation.title_for(request.user),
                    "url": reverse("group_call_room", args=[salle.room]),
                }
            }
        )
    return JsonResponse({"call": None})


@login_required
@require_POST
def group_call_end(request, room):
    salle = get_object_or_404(GroupCall, room=room)
    _membership_or_404(salle.conversation, request.user)
    if salle.started_by_id == request.user.pk or request.user.is_staff:
        if salle.status == "active":
            salle.status = "ended"
            salle.ended_at = timezone.now()
            salle.save(update_fields=["status", "ended_at"])
    if request.headers.get("x-requested-with") == "XMLHttpRequest":
        return JsonResponse({"ok": True, "status": salle.status})
    return redirect("conversation", pk=salle.conversation_id)


@login_required
def join_group(request, code):
    """Rejoint un groupe avec le lien d'invitation, comme sur WhatsApp."""
    conversation = get_object_or_404(Conversation, kind="group", invite_code=code)
    if conversation.participants.filter(user=request.user).exists():
        flash.info(request, "Vous faites déjà partie de ce groupe.")
        return redirect("conversation", pk=conversation.pk)
    owner = conversation.created_by
    if owner is not None and is_blocked_between(request.user, owner):
        flash.error(request, "Impossible de rejoindre ce groupe.")
        return redirect("groups_home")
    Participant.objects.create(conversation=conversation, user=request.user, role="member")
    _notify_group(
        conversation,
        request.user,
        f"{request.user.profile.name} a rejoint le groupe avec le lien d'invitation.",
    )
    flash.success(request, f"Vous avez rejoint « {conversation.title or 'le groupe'} ».")
    return redirect("conversation", pk=conversation.pk)


@login_required
def group_info(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk, kind="group")
    participant = _membership_or_404(conversation, request.user)
    is_admin = participant.is_admin
    is_creator = conversation.created_by_id == request.user.pk

    if request.method == "POST":
        action = (request.POST.get("action") or "").strip()
        try:
            participant_id = int(request.POST.get("participant_id") or 0)
        except (TypeError, ValueError):
            participant_id = 0
        target = None
        if participant_id:
            target = (
                conversation.participants.filter(pk=participant_id)
                .select_related("user", "user__profile")
                .first()
            )
        actor_name = request.user.profile.name

        if action in ("rename", "describe"):
            if not (is_admin or conversation.who_can_edit == "all"):
                flash.error(request, "Seuls les administrateurs peuvent modifier les informations du groupe.")
                return redirect("group_info", pk=conversation.pk)
            fields = []
            if action == "rename":
                title = (request.POST.get("title") or "").strip()[:80]
                if not title:
                    flash.error(request, "Le nom du groupe est obligatoire.")
                    return redirect("group_info", pk=conversation.pk)
                avatar = request.FILES.get("avatar")
                if avatar:
                    try:
                        avatar = validate_upload(avatar, "image")
                    except ValidationError as exc:
                        flash.error(request, " ".join(exc.messages))
                        return redirect("group_info", pk=conversation.pk)
                    conversation.avatar = avatar
                    fields.append("avatar")
                if title != conversation.title:
                    conversation.title = title
                    fields.append("title")
                    _notify_group(
                        conversation,
                        request.user,
                        f"{actor_name} a changé le nom du groupe en « {title} ».",
                    )
                flash.success(request, "Groupe mis à jour.")
            else:
                description = (request.POST.get("description") or "").strip()[:500]
                if description != conversation.description:
                    conversation.description = description
                    fields.append("description")
                    _notify_group(
                        conversation,
                        request.user,
                        f"{actor_name} a modifié la description du groupe.",
                    )
                flash.success(request, "Description enregistrée.")
            if fields:
                conversation.save(update_fields=fields)
            return redirect("group_info", pk=conversation.pk)

        if action == "permissions":
            if not is_admin:
                flash.error(request, "Seuls les administrateurs peuvent changer les autorisations.")
                return redirect("group_info", pk=conversation.pk)
            fields = []
            for field in ("who_can_send", "who_can_edit", "who_can_add"):
                value = (request.POST.get(field) or "").strip()
                if value in ("all", "admin") and getattr(conversation, field) != value:
                    setattr(conversation, field, value)
                    fields.append(field)
            if fields:
                conversation.save(update_fields=fields)
                _notify_group(
                    conversation,
                    request.user,
                    f"{actor_name} a modifié les autorisations du groupe.",
                )
                flash.success(request, "Autorisations mises à jour.")
            return redirect("group_info", pk=conversation.pk)

        if action == "mute":
            duration = (request.POST.get("duration") or "off").strip()
            now = timezone.now()
            if duration == "8h":
                participant.muted_until = now + timedelta(hours=8)
            elif duration == "1w":
                participant.muted_until = now + timedelta(days=7)
            elif duration == "always":
                participant.muted_until = now + timedelta(days=3650)
            else:
                participant.muted_until = None
            participant.save(update_fields=["muted_until"])
            if participant.muted_until:
                flash.success(request, "Ce groupe est en sourdine : vous ne recevrez plus ses notifications.")
            else:
                flash.success(request, "Notifications du groupe réactivées.")
            return redirect("group_info", pk=conversation.pk)

        if action == "newlink":
            if not is_admin:
                flash.error(request, "Seuls les administrateurs peuvent réinitialiser le lien d'invitation.")
                return redirect("group_info", pk=conversation.pk)
            conversation.invite_code = ""
            conversation.save(update_fields=["invite_code"])
            conversation.ensure_invite_code()
            flash.success(request, "Nouveau lien d'invitation créé : l'ancien lien ne fonctionne plus.")
            return redirect("group_info", pk=conversation.pk)

        if action == "add":
            if not (is_admin or conversation.who_can_add == "all"):
                flash.error(request, "Seuls les administrateurs peuvent ajouter des participants.")
                return redirect("group_info", pk=conversation.pk)
            raw = (request.POST.get("members") or "").replace("\n", ",")
            names = [name.strip().lstrip("@") for name in raw.split(",") if name.strip()]
            names += [
                name.strip().lstrip("@")
                for name in request.POST.getlist("member")
                if name.strip()
            ]
            existing = set(conversation.participants.values_list("user_id", flat=True))
            added = []
            for username in names:
                user = User.objects.filter(username__iexact=username).first()
                if user is None or user.pk in existing or user.pk == request.user.pk:
                    continue
                if is_blocked_between(request.user, user):
                    continue
                Participant.objects.create(conversation=conversation, user=user, role="member")
                existing.add(user.pk)
                added.append(user)
            if added:
                names_text = ", ".join(item.profile.name for item in added)
                notify_many(
                    added,
                    request.user,
                    "system",
                    f"{actor_name} vous a ajouté au groupe « {conversation.title} ».",
                    reverse("conversation", args=[conversation.pk]),
                )
                _notify_group(conversation, request.user, f"{actor_name} a ajouté {names_text}.")
                flash.success(request, f"{len(added)} participant(s) ajouté(s).")
            else:
                flash.warning(request, "Aucun participant ajouté. Vérifiez les noms d'utilisateur.")
            return redirect("group_info", pk=conversation.pk)

        if action == "remove" and target:
            if not is_admin:
                flash.error(request, "Seuls les administrateurs peuvent retirer un participant.")
                return redirect("group_info", pk=conversation.pk)
            if target.user_id == conversation.created_by_id:
                flash.error(request, "Le créateur du groupe ne peut pas être retiré.")
                return redirect("group_info", pk=conversation.pk)
            removed_name = target.user.profile.name
            removed_user = target.user
            target.delete()
            if not conversation.participants.exists():
                conversation.delete()
                return redirect("groups_home")
            _notify_group(conversation, request.user, f"{actor_name} a retiré {removed_name}.")
            try:
                notify(
                    removed_user,
                    request.user,
                    "system",
                    f"{actor_name} vous a retiré du groupe « {conversation.title} ».",
                    reverse("groups_home"),
                )
            except Exception:
                pass
            flash.success(request, f"{removed_name} a été retiré du groupe.")
            return redirect("group_info", pk=conversation.pk)

        if action in ("promote", "demote") and target:
            if not is_admin:
                flash.error(request, "Seuls les administrateurs peuvent changer les rôles.")
                return redirect("group_info", pk=conversation.pk)
            target_name = target.user.profile.name
            if action == "promote" and not target.is_admin:
                target.role = "admin"
                target.save(update_fields=["role"])
                _notify_group(conversation, request.user, f"{target_name} est maintenant administrateur.")
                flash.success(request, f"{target_name} est maintenant administrateur.")
            elif action == "demote" and target.is_admin:
                if target.user_id == conversation.created_by_id:
                    flash.error(request, "Le créateur du groupe reste administrateur.")
                elif conversation.participants.filter(role="admin").count() <= 1:
                    flash.error(request, "Il faut au moins un administrateur dans le groupe.")
                else:
                    target.role = "member"
                    target.save(update_fields=["role"])
                    _notify_group(conversation, request.user, f"{target_name} n'est plus administrateur.")
                    flash.success(request, f"{target_name} est maintenant membre.")
            return redirect("group_info", pk=conversation.pk)

        if action == "leave":
            remaining = conversation.participants.exclude(pk=participant.pk)
            if participant.is_admin and not remaining.filter(role="admin").exists():
                successor = remaining.order_by("joined_at").first()
                if successor is not None:
                    successor.role = "admin"
                    successor.save(update_fields=["role"])
            participant.delete()
            if not conversation.participants.exists():
                conversation.delete()
            else:
                _notify_group(conversation, request.user, f"{actor_name} a quitté le groupe.")
                flash.info(request, "Vous avez quitté le groupe.")
            return redirect("groups_home")

        if action == "delete":
            if not is_creator:
                flash.error(request, "Seul le créateur peut supprimer le groupe.")
                return redirect("group_info", pk=conversation.pk)
            _notify_group(
                conversation,
                request.user,
                f"{actor_name} a supprimé le groupe « {conversation.title} ».",
            )
            conversation.delete()
            flash.success(request, "Groupe supprimé.")
            return redirect("groups_home")

        return redirect("group_info", pk=conversation.pk)

    members_list = list(
        conversation.participants.select_related("user", "user__profile").order_by("role", "joined_at")
    )
    members_list.sort(key=lambda item: (0 if item.user_id == conversation.created_by_id else (1 if item.is_admin else 2), item.user.profile.name.lower()))
    context = {
        "conversation": conversation,
        "participant": participant,
        "members_list": members_list,
        "is_admin": is_admin,
        "is_creator": is_creator,
        "can_edit_info": is_admin or conversation.who_can_edit == "all",
        "can_add": is_admin or conversation.who_can_add == "all",
        "admin_count": sum(1 for item in members_list if item.is_admin),
        "messages_count": conversation.messages.count(),
        "invite_url": request.build_absolute_uri(
            reverse("join_group", args=[conversation.ensure_invite_code()])
        ),
        "friends": User.objects.filter(pk__in=friend_ids(request.user))
        .exclude(pk__in=conversation.participants.values_list("user_id", flat=True))
        .select_related("profile")
        .order_by("profile__display_name"),
        "is_muted": participant.is_muted,
        "muted_until": participant.muted_until,
    }
    return render(request, "chat/group_info.html", context)


# ---------------------------------------------------------------------------
# Appels audio et vidéo (WebRTC, signalisation par polling HTTP)
# ---------------------------------------------------------------------------


def _call_payload(request):
    try:
        data = json.loads((request.body or b"{}").decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        data = {}
    return data if isinstance(data, dict) else {}


def _clean_sdp(raw):
    """Garde le SDP intact : Chrome exige des fins de ligne \\r\\n et un \\r\\n final."""
    text = (raw or "").strip()
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    return text + "\r\n"


def _safe_list(raw):
    try:
        value = json.loads(raw or "[]")
    except (TypeError, ValueError):
        return []
    return value if isinstance(value, list) else []


@login_required
@require_POST
def start_call(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    _membership_or_404(conversation, request.user)
    if conversation.kind != "private":
        return JsonResponse(
            {"ok": False, "error": "Les appels ne sont disponibles que dans les discussions privées."},
            status=400,
        )
    payload = _call_payload(request)
    kind = payload.get("kind") if payload.get("kind") in ("audio", "video") else "audio"
    offer = _clean_sdp(payload.get("offer"))
    callee = conversation.members.exclude(pk=request.user.pk).first()
    if callee is None or not are_friends(request.user, callee):
        return JsonResponse(
            {"ok": False, "error": "Vous devez être amis pour vous appeler."}, status=403
        )
    if is_blocked_between(request.user, callee):
        return JsonResponse({"ok": False, "error": "Cette personne est bloquée."}, status=403)
    now = timezone.now()
    for active in Call.objects.filter(
        conversation=conversation, status__in=["ringing", "accepted"]
    ).filter(Q(caller=request.user) | Q(callee=request.user)):
        if active.status == "ringing" and active.accepted_at is None:
            active.status = "missed"
            active.ended_at = now
            active.save(update_fields=["status", "ended_at"])
            try:
                notify(
                    active.callee,
                    active.caller,
                    "system",
                    f"Appel manqué de {active.caller.profile.name}.",
                    reverse("conversation", args=[conversation.pk]),
                )
            except Exception:
                pass
        else:
            active.status = "ended"
            active.ended_at = now
            active.save(update_fields=["status", "ended_at"])
    call = Call.objects.create(
        conversation=conversation,
        caller=request.user,
        callee=callee,
        kind=kind,
        status="ringing",
        offer=offer,
    )
    try:
        notify(
            callee,
            request.user,
            "system",
            f"{request.user.profile.name} vous appelle en {'vidéo' if kind == 'video' else 'audio'}.",
            reverse("conversation", args=[conversation.pk]),
        )
    except Exception:
        pass
    return JsonResponse({"ok": True, "call_id": call.pk})


@login_required
def incoming_call(request, pk):
    conversation = get_object_or_404(Conversation, pk=pk)
    _membership_or_404(conversation, request.user)
    _finalize_stale_calls(request.user)
    cutoff = timezone.now() - timedelta(seconds=75)
    call = (
        Call.objects.filter(
            conversation=conversation,
            callee=request.user,
            status="ringing",
            created_at__gte=cutoff,
        )
        .select_related("caller__profile")
        .order_by("-created_at")
        .first()
    )
    if call is None:
        return JsonResponse({"call": None})
    return JsonResponse(
        {
            "call": {
                "id": call.pk,
                "kind": call.kind,
                "caller_name": call.caller.profile.name,
            }
        }
    )


@login_required
def call_state(request, call_id):
    call = get_object_or_404(Call, pk=call_id)
    if request.user.pk not in (call.caller_id, call.callee_id):
        from django.http import Http404

        raise Http404("Appel introuvable.")
    if call.status == "ringing" and call.accepted_at is None and call.created_at < timezone.now() - timedelta(seconds=75):
        _finalize_stale_calls(call.callee)
        call.refresh_from_db()
    is_caller = request.user.pk == call.caller_id
    peer = call.callee if is_caller else call.caller
    return JsonResponse(
        {
            "id": call.pk,
            "status": call.status,
            "kind": call.kind,
            "is_caller": is_caller,
            "peer_name": peer.profile.name,
            "offer": "" if is_caller else call.offer,
            "answer": call.answer if is_caller else "",
            "candidates": _safe_list(call.callee_ice if is_caller else call.caller_ice),
        }
    )


@login_required
@require_POST
def call_response(request, call_id):
    call = get_object_or_404(Call, pk=call_id)
    if call.callee_id != request.user.pk:
        return JsonResponse({"ok": False, "error": "Action réservée au destinataire."}, status=403)
    if call.status != "ringing":
        return JsonResponse(
            {"ok": False, "error": "Cet appel n'est plus en attente.", "status": call.status},
            status=409,
        )
    payload = _call_payload(request)
    now = timezone.now()
    if payload.get("action") == "accept":
        call.status = "accepted"
        call.answer = _clean_sdp(payload.get("answer"))
        call.accepted_at = now
        call.save(update_fields=["status", "answer", "accepted_at"])
        return JsonResponse({"ok": True, "status": "accepted"})
    call.status = "declined"
    call.ended_at = now
    call.save(update_fields=["status", "ended_at"])
    return JsonResponse({"ok": True, "status": "declined"})


@login_required
@require_POST
def end_call(request, call_id):
    call = get_object_or_404(Call, pk=call_id)
    if request.user.pk not in (call.caller_id, call.callee_id):
        from django.http import Http404

        raise Http404("Appel introuvable.")
    if call.status in ("ringing", "accepted"):
        now = timezone.now()
        if call.status == "ringing" and call.accepted_at is None:
            call.status = "missed"
            call.ended_at = now
            call.save(update_fields=["status", "ended_at"])
            if request.user.pk == call.caller_id:
                try:
                    notify(
                        call.callee,
                        call.caller,
                        "system",
                        f"Appel manqué de {call.caller.profile.name}.",
                        reverse("conversation", args=[call.conversation_id]),
                    )
                except Exception:
                    pass
        else:
            call.status = "ended"
            call.ended_at = now
            call.save(update_fields=["status", "ended_at"])
    return JsonResponse({"ok": True, "status": call.status})


@login_required
@require_POST
def call_ice(request, call_id):
    call = get_object_or_404(Call, pk=call_id)
    if request.user.pk not in (call.caller_id, call.callee_id):
        return JsonResponse({"ok": False, "error": "Appel introuvable."}, status=404)
    payload = _call_payload(request)
    candidate = payload.get("candidate")
    if not candidate:
        return JsonResponse({"ok": True})
    field = "caller_ice" if request.user.pk == call.caller_id else "callee_ice"
    candidates = _safe_list(getattr(call, field))
    candidates.append(candidate)
    if len(candidates) > 120:
        candidates = candidates[-100:]
    setattr(call, field, json.dumps(candidates))
    call.save(update_fields=[field])
    return JsonResponse({"ok": True})


@login_required
@require_POST
def e2ee_cle_publique(request):
    """Enregistre la clé publique de chiffrement de l'appareil (jamais la clé privée)."""
    cle = (request.POST.get("cle") or "").strip()
    if not cle or len(cle) > 4000:
        return JsonResponse({"ok": False, "error": "Clé invalide."}, status=400)
    try:
        data = json.loads(cle)
    except Exception:
        return JsonResponse({"ok": False, "error": "Clé invalide."}, status=400)
    if not isinstance(data, dict) or data.get("kty") != "EC" or not data.get("x") or not data.get("y"):
        return JsonResponse({"ok": False, "error": "Clé invalide."}, status=400)
    enregistrer_cle(request.user.pk, cle)
    return JsonResponse({"ok": True})


@login_required
def e2ee_cle_utilisateur(request, user_id):
    """Rend la clé publique d'un utilisateur pour que le téléphone chiffre pour lui."""
    return JsonResponse({"ok": True, "cle": lire_cle(user_id)})


@login_required
@require_POST
def e2ee_secours_enregistrer(request):
    """Enregistre la sauvegarde chiffree de la cle privee (code personnel choisi par l'utilisateur)."""
    blob = (request.POST.get("blob") or "").strip()
    if not blob.startswith("LUSB1.") or len(blob) > 8000:
        return JsonResponse({"ok": False, "error": "Sauvegarde invalide."}, status=400)
    enregistrer_secours(request.user.pk, blob)
    return JsonResponse({"ok": True})


@login_required
def e2ee_secours_lire(request):
    """Renvoie la sauvegarde chiffree de l'utilisateur connecte (GET)."""
    return JsonResponse({"ok": True, "blob": lire_secours(request.user.pk)})
