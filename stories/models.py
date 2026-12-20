from datetime import timedelta

from django.conf import settings
from django.db import models
from django.urls import reverse
from django.utils import timezone

KIND_CHOICES = [("text", "Texte"), ("photo", "Photo"), ("video", "Vidéo")]
FONT_CHOICES = [
    ("classic", "Classique"),
    ("serif", "Serif"),
    ("hand", "Manuscrite"),
    ("mono", "Machine"),
]


class Story(models.Model):
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="stories"
    )
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default="text")
    text = models.CharField("texte", max_length=300, blank=True)
    media = models.FileField("média", upload_to="stories/", blank=True)
    background = models.CharField("couleur de fond", max_length=9, default="#1f7a6c")
    font = models.CharField(
        "police", max_length=12, choices=FONT_CHOICES, default="classic"
    )
    audience = models.CharField(
        "audience",
        max_length=10,
        choices=[("public", "Public"), ("friends", "Amis"), ("private", "Moi seul")],
        default="friends",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField("expire le", null=True, blank=True)
    views = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="StoryView", related_name="seen_stories"
    )

    class Meta:
        verbose_name = "statut"
        verbose_name_plural = "statuts"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Statut de {self.author} · {self.created_at:%d/%m/%Y}"

    def save(self, *args, **kwargs):
        if self.expires_at is None:
            self.expires_at = timezone.now() + timedelta(hours=24)
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("story_detail", args=[self.pk])

    @property
    def is_active(self):
        return self.expires_at > timezone.now()

    @property
    def views_count(self):
        return self.story_views.count()


class StoryView(models.Model):
    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="story_views")
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_views"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("story", "viewer")


class StoryReaction(models.Model):
    """Réaction emoji d'un ami à un statut, comme dans WhatsApp."""

    story = models.ForeignKey(Story, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="story_reactions"
    )
    emoji = models.CharField(max_length=8, default="❤️")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("story", "user")
