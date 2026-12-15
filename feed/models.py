from django.conf import settings
from django.db import models
from django.urls import reverse

AUDIENCE_CHOICES = [
    ("public", "Public"),
    ("friends", "Amis"),
    ("private", "Moi seul"),
]

REACTION_CHOICES = [
    ("like", "J'aime"),
    ("love", "J'adore"),
    ("haha", "Haha"),
    ("wow", "Wouah"),
    ("sad", "Triste"),
    ("angry", "Grr"),
]

REACTION_EMOJI = {
    "like": "👍",
    "love": "❤️",
    "haha": "😄",
    "wow": "😮",
    "sad": "😢",
    "angry": "😠",
}


class Post(models.Model):
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="posts"
    )
    page = models.ForeignKey(
        "directory.Page",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="posts",
    )
    body = models.TextField("message", max_length=2000, blank=True)
    image = models.FileField("image", upload_to="posts/", blank=True)
    video = models.FileField("vidéo", upload_to="posts/videos/", blank=True)
    audio = models.FileField("note vocale", upload_to="posts/audio/", blank=True)
    audience = models.CharField(
        "audience", max_length=10, choices=AUDIENCE_CHOICES, default="public"
    )
    shared_from = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shares",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "publication"
        verbose_name_plural = "publications"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["-created_at"])]

    def __str__(self):
        return f"{self.author} : {self.body[:40]}"

    def get_absolute_url(self):
        return reverse("post_detail", args=[self.pk])

    @property
    def reactions_count(self):
        return self.reactions.count()

    @property
    def comments_count(self):
        return self.comments.count()

    def reaction_summary(self):
        summary = {}
        for reaction in self.reactions.all():
            summary[reaction.kind] = summary.get(reaction.kind, 0) + 1
        return summary

    def my_reaction(self, user):
        if not user.is_authenticated:
            return None
        reaction = self.reactions.filter(user=user).first()
        return reaction.kind if reaction else None


class Reaction(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="reactions")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reactions"
    )
    kind = models.CharField(max_length=10, choices=REACTION_CHOICES, default="like")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "user")

    def __str__(self):
        return f"{self.user} · {self.kind}"


class Comment(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="comments"
    )
    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="replies"
    )
    body = models.CharField("commentaire", max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "commentaire"
        verbose_name_plural = "commentaires"
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author} : {self.body[:40]}"


class Share(models.Model):
    CHANNEL_CHOICES = [("feed", "Fil"), ("message", "Message")]

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="share_records")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="shares"
    )
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES, default="feed")
    conversation = models.ForeignKey(
        "chat.Conversation",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="shared_posts",
    )
    created_at = models.DateTimeField(auto_now_add=True)


class SavedPost(models.Model):
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="saved_by")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_posts"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("post", "user")
