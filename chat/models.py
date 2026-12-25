from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone


class Conversation(models.Model):
    KIND_CHOICES = [("private", "Discussion"), ("group", "Groupe")]

    kind = models.CharField("type", max_length=10, choices=KIND_CHOICES, default="private")
    title = models.CharField("nom du groupe", max_length=80, blank=True)
    avatar = models.FileField("photo", upload_to="groups/", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_conversations",
    )
    description = models.TextField("description", max_length=500, blank=True, default="")
    who_can_send = models.CharField(
        "qui peut envoyer des messages",
        max_length=10,
        choices=[("all", "Tous les participants"), ("admin", "Administrateurs uniquement")],
        default="all",
    )
    who_can_edit = models.CharField(
        "qui peut modifier les infos du groupe",
        max_length=10,
        choices=[("all", "Tous les participants"), ("admin", "Administrateurs uniquement")],
        default="all",
    )
    who_can_add = models.CharField(
        "qui peut ajouter des participants",
        max_length=10,
        choices=[("all", "Tous les participants"), ("admin", "Administrateurs uniquement")],
        default="all",
    )
    invite_code = models.CharField(
        "code d'invitation", max_length=32, blank=True, default="", db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)
    last_message_at = models.DateTimeField("dernier message", default=timezone.now)
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="Participant", related_name="conversations"
    )

    class Meta:
        verbose_name = "discussion"
        verbose_name_plural = "discussions"
        ordering = ["-last_message_at"]

    def __str__(self):
        return self.title or f"Discussion #{self.pk}"

    def get_absolute_url(self):
        return reverse("conversation", args=[self.pk])

    def ensure_invite_code(self):
        """Code du lien d'invitation, créé au premier besoin."""
        if not self.invite_code:
            import secrets

            alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
            code = "".join(secrets.choice(alphabet) for _ in range(10))
            Conversation.objects.filter(pk=self.pk).update(invite_code=code)
            self.invite_code = code
        return self.invite_code

    def title_for(self, user):
        if self.kind == "group":
            return self.title or "Groupe sans nom"
        other = self.members.exclude(pk=user.pk).select_related("profile").first()
        return other.profile.name if other else "Discussion"

    def avatar_source(self, user):
        if self.kind == "group":
            return self.avatar
        other = self.members.exclude(pk=user.pk).select_related("profile").first()
        return other.profile.avatar if other else None

    def last_message(self):
        return self.messages.select_related("author", "author__profile").last()

    def unread_for(self, user):
        participant = self.participants.filter(user=user).first()
        if participant is None:
            return 0
        queryset = self.messages.exclude(author=user).exclude(kind="system")
        if participant.last_read_at:
            queryset = queryset.filter(created_at__gt=participant.last_read_at)
        return queryset.count()


class Participant(models.Model):
    ROLE_CHOICES = [("admin", "Administrateur"), ("member", "Membre")]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="participants"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="participations"
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES, default="member")
    joined_at = models.DateTimeField(auto_now_add=True)
    last_read_at = models.DateTimeField(null=True, blank=True)
    typing_at = models.DateTimeField("en train d'écrire", null=True, blank=True)
    muted_until = models.DateTimeField("muet jusqu'à", null=True, blank=True)

    class Meta:
        verbose_name = "participant"
        verbose_name_plural = "participants"
        unique_together = ("conversation", "user")

    def __str__(self):
        return f"{self.user} dans {self.conversation}"

    @property
    def is_admin(self):
        return self.role == "admin"

    @property
    def is_muted(self):
        return bool(self.muted_until and self.muted_until > timezone.now())


class Message(models.Model):
    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="messages"
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="messages"
    )
    body = models.TextField("message", max_length=4000, blank=True)
    attachment = models.FileField("pièce jointe", upload_to="messages/", blank=True)
    reply_to = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replies",
    )
    pinned = models.BooleanField("épinglé", default=False)
    kind = models.CharField(
        "type",
        max_length=10,
        choices=[("text", "Message"), ("system", "Système")],
        default="text",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "message"
        verbose_name_plural = "messages"
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"])]

    CHIFFRE_PREFIXES = ("lu1:", "lu3:", "lu4:")

    @property
    def est_chiffre(self):
        """Vrai si le texte est chiffré de bout en bout (illisible pour le serveur)."""
        return (self.body or "").startswith(self.CHIFFRE_PREFIXES)

    @property
    def apercu(self):
        return "🔒 Message chiffré" if self.est_chiffre else self.body

    def __str__(self):
        return f"{self.author} : {self.apercu[:40]}"

    def reactions_summary(self):
        summary = {}
        for reaction in self.reactions.all():
            summary.setdefault(reaction.emoji, []).append(reaction.user_id)
        return summary


class MessageReaction(models.Model):
    message = models.ForeignKey(
        Message, on_delete=models.CASCADE, related_name="reactions"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="message_reactions"
    )
    emoji = models.CharField(max_length=8, default="👍")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("message", "user")


class Call(models.Model):
    """Appel audio ou vidéo entre les deux membres d'une discussion privée.

    La signalisation WebRTC (offre, réponse, candidats ICE) transite par la base
    et les vues de polling ; le son et l'image passent en direct entre les pairs.
    """

    KIND_CHOICES = [("audio", "Audio"), ("video", "Vidéo")]
    STATUS_CHOICES = [
        ("ringing", "Sonnerie"),
        ("accepted", "En cours"),
        ("declined", "Refusé"),
        ("missed", "Manqué"),
        ("ended", "Terminé"),
    ]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="calls"
    )
    caller = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="outgoing_calls",
    )
    callee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="incoming_calls",
    )
    kind = models.CharField("type", max_length=8, choices=KIND_CHOICES, default="audio")
    status = models.CharField(
        "état", max_length=10, choices=STATUS_CHOICES, default="ringing"
    )
    offer = models.TextField(blank=True, default="")
    answer = models.TextField(blank=True, default="")
    caller_ice = models.TextField(blank=True, default="[]")
    callee_ice = models.TextField(blank=True, default="[]")
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "appel"
        verbose_name_plural = "appels"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Appel {self.kind} {self.caller} → {self.callee} ({self.status})"


class GroupCall(models.Model):
    """Appel audio ou vidéo de groupe, en direct entre les membres (WebRTC)."""

    KIND_CHOICES = [("audio", "Audio"), ("video", "Vidéo")]
    STATUS_CHOICES = [("active", "En cours"), ("ended", "Terminé")]

    conversation = models.ForeignKey(
        Conversation, on_delete=models.CASCADE, related_name="group_calls"
    )
    started_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="started_group_calls",
    )
    kind = models.CharField("type", max_length=8, choices=KIND_CHOICES, default="audio")
    room = models.CharField("salle", max_length=90, unique=True)
    status = models.CharField("état", max_length=10, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "appel de groupe"
        verbose_name_plural = "appels de groupe"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Appel {self.kind} · {self.conversation} · {self.room}"


class GroupCallInvite(models.Model):
    """Invitation d'un membre du groupe à un appel de groupe."""

    STATE_CHOICES = [
        ("invited", "Invité"),
        ("accepted", "A rejoint"),
        ("declined", "Refusé"),
    ]
    call = models.ForeignKey(
        GroupCall, on_delete=models.CASCADE, related_name="invitations"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_call_invitations",
    )
    state = models.CharField("état", max_length=10, choices=STATE_CHOICES, default="invited")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "invitation d'appel de groupe"
        verbose_name_plural = "invitations d'appel de groupe"
        unique_together = ("call", "user")


class GroupCallMember(models.Model):
    """Session active d'un participant dans un appel de groupe (une par page ouverte)."""

    call = models.ForeignKey(
        GroupCall, on_delete=models.CASCADE, related_name="members"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_call_sessions",
    )
    joined_at = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(default=timezone.now)
    left_at = models.DateTimeField(null=True, blank=True)
    mic_on = models.BooleanField(default=True)
    cam_on = models.BooleanField(default=True)

    class Meta:
        verbose_name = "participant à un appel de groupe"
        verbose_name_plural = "participants à un appel de groupe"
        ordering = ["id"]


class GroupCallSignal(models.Model):
    """Message de signalisation WebRTC (offre, réponse, candidat ICE) entre deux membres."""

    KIND_CHOICES = [("offer", "Offre"), ("answer", "Réponse"), ("ice", "Candidat")]
    call = models.ForeignKey(
        GroupCall, on_delete=models.CASCADE, related_name="signals"
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_call_signals_sent",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="group_call_signals_received",
    )
    kind = models.CharField("type", max_length=10, choices=KIND_CHOICES)
    payload = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "signal d'appel de groupe"
        verbose_name_plural = "signaux d'appel de groupe"
        indexes = [models.Index(fields=["call", "recipient", "id"])]
