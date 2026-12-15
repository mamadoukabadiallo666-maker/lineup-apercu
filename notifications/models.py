from django.conf import settings
from django.db import models

KIND_CHOICES = [
    ("like", "Réaction"),
    ("comment", "Commentaire"),
    ("follow", "Abonnement"),
    ("friend", "Ami"),
    ("message", "Message"),
    ("share", "Partage"),
    ("mention", "Mention"),
    ("event", "Événement"),
    ("system", "Système"),
]


class Notification(models.Model):
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actions_notifiees",
    )
    kind = models.CharField("type", max_length=20, choices=KIND_CHOICES, default="system")
    text = models.CharField("texte", max_length=255)
    url = models.CharField("lien", max_length=255, blank=True)
    is_read = models.BooleanField("lue", default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "notification"
        verbose_name_plural = "notifications"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.recipient} · {self.text[:40]}"
