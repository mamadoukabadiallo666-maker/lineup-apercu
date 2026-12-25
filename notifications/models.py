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
    ("call", "Appel"),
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


class DeviceToken(models.Model):
    """Un appareil (telephone) abonne aux notifications push pour un utilisateur."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="device_tokens"
    )
    token = models.CharField("jeton d'appareil", max_length=255, unique=True)
    platform = models.CharField("plateforme", max_length=20, default="android")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "appareil pour notifications push"
        verbose_name_plural = "appareils pour notifications push"

    def __str__(self):
        return f"{self.user} · {self.platform} · {self.token[:12]}…"


class PushSettings(models.Model):
    """Cle de compte de service Firebase, chiffree, saisie par l'administrateur."""

    project_id = models.CharField("projet Firebase", max_length=100, blank=True, default="")
    service_account_enc = models.TextField("cle de service chiffree", blank=True, default="")
    updated_at = models.DateTimeField("mis a jour le", auto_now=True)

    class Meta:
        verbose_name = "configuration notifications push"
        verbose_name_plural = "configuration notifications push"

    def __str__(self):
        return self.project_id or "Configuration push (incomplete)"
