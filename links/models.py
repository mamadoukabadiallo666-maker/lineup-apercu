import secrets

from django.conf import settings
from django.db import models
from django.urls import reverse

TARGET_CHOICES = [
    ("profile", "Profil"),
    ("post", "Publication"),
    ("group", "Groupe"),
    ("page", "Page"),
    ("event", "Événement"),
    ("listing", "Annonce"),
    ("story", "Statut"),
]


def generate_code():
    alphabet = "abcdefghijkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alphabet) for _ in range(7))


class ShortLink(models.Model):
    code = models.CharField(max_length=10, unique=True, default=generate_code)
    target_type = models.CharField(max_length=20, choices=TARGET_CHOICES)
    target_id = models.PositiveIntegerField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="short_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    clicks = models.PositiveIntegerField(default=0)

    class Meta:
        verbose_name = "lien court"
        verbose_name_plural = "liens courts"
        unique_together = ("target_type", "target_id")
        indexes = [models.Index(fields=["target_type", "target_id"])]

    def __str__(self):
        return f"/l/{self.code}/ → {self.target_type}:{self.target_id}"

    def get_absolute_url(self):
        return reverse("short_link", args=[self.code])

    def resolve(self):
        from django.apps import apps

        mapping = {
            "profile": ("accounts", "Profile", None),
            "post": ("feed", "Post", None),
            "group": ("chat", "Conversation", None),
            "page": ("directory", "Page", None),
            "event": ("directory", "Event", None),
            "listing": ("directory", "Listing", None),
            "story": ("stories", "Story", None),
        }
        if self.target_type not in mapping:
            return None
        app_label, model_name, attribute = mapping[self.target_type]
        model = apps.get_model(app_label, model_name)
        try:
            obj = model.objects.get(pk=self.target_id)
        except model.DoesNotExist:
            return None
        if attribute:
            return getattr(obj, attribute, None)
        return obj
