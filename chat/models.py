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
        queryset = self.messages.exclude(author=user)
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

    class Meta:
        verbose_name = "participant"
        verbose_name_plural = "participants"
        unique_together = ("conversation", "user")

    def __str__(self):
        return f"{self.user} dans {self.conversation}"

    @property
    def is_admin(self):
        return self.role == "admin"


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
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "message"
        verbose_name_plural = "messages"
        ordering = ["created_at"]
        indexes = [models.Index(fields=["conversation", "created_at"])]

    def __str__(self):
        return f"{self.author} : {self.body[:40]}"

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
