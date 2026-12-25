from django.conf import settings
from django.db import models
from django.utils import timezone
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
    live_stream = models.OneToOneField(
        "LiveStream",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="replay_post",
        verbose_name="direct d'origine",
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

    @property
    def shares_count(self):
        return self.share_records.count()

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


class Reel(models.Model):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reels")
    video = models.FileField("vidéo du reel", upload_to="reels/")
    caption = models.CharField("légende", max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "reel"
        verbose_name_plural = "reels"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Reel de {self.author} ({self.pk})"

    @property
    def likes_count(self):
        return self.likes.count()

    def reaction_summary(self):
        summary = {}
        for reaction in self.likes.all():
            summary[reaction.kind] = summary.get(reaction.kind, 0) + 1
        return summary

    def my_reaction_kind(self, user):
        if not getattr(user, "is_authenticated", False):
            return ""
        reaction = self.likes.filter(user=user).first()
        return reaction.kind if reaction else ""

    def liked_by(self, user):
        return bool(self.my_reaction_kind(user))


class ReelLike(models.Model):
    reel = models.ForeignKey(Reel, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reel_likes")
    kind = models.CharField("réaction", max_length=10, choices=REACTION_CHOICES, default="like")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("reel", "user")


class ReelComment(models.Model):
    reel = models.ForeignKey(Reel, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reel_comments")
    body = models.CharField("commentaire", max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"{self.author} · {self.body[:40]}"



class ReelSave(models.Model):
    reel = models.ForeignKey(Reel, on_delete=models.CASCADE, related_name="saves")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_reels")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("reel", "user")


class ReelShare(models.Model):
    reel = models.ForeignKey(Reel, on_delete=models.CASCADE, related_name="share_records")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reel_shares",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

class LiveStream(models.Model):
    STATUS_CHOICES = [("created", "En préparation"), ("live", "En direct"), ("ended", "Terminé")]
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="live_streams")
    title = models.CharField("titre", max_length=120)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="created")
    started_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_heartbeat = models.DateTimeField(default=timezone.now)
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "direct"
        verbose_name_plural = "directs"
        ordering = ["-created_at"]

    def __str__(self):
        return f"Direct de {self.host} : {self.title}"


class LiveClip(models.Model):
    stream = models.ForeignKey(LiveStream, on_delete=models.CASCADE, related_name="clips")
    video = models.FileField("segment", upload_to="live/")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "pk"]


class LiveViewer(models.Model):
    stream = models.ForeignKey(LiveStream, on_delete=models.CASCADE, related_name="viewers")
    key = models.CharField(max_length=64)
    last_seen = models.DateTimeField(default=timezone.now)

    class Meta:
        unique_together = ("stream", "key")


class LiveComment(models.Model):
    stream = models.ForeignKey(LiveStream, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="live_comments")
    body = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class HiddenPost(models.Model):
    """Publication masquée par un utilisateur (« Masquer cette publication »)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="hidden_posts",
        verbose_name="utilisateur",
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="hidden_by")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "publication masquée"
        verbose_name_plural = "publications masquées"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "post"], name="unique_hidden_post")
        ]

    def __str__(self):
        return f"{self.user} masque la publication {self.post_id}"


class MutedAuthor(models.Model):
    """Sourdine : ne plus voir les publications d'une personne pendant 30 jours."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="muted_authors",
        verbose_name="utilisateur",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="muted_by",
        verbose_name="auteur mis en sourdine",
    )
    until = models.DateTimeField("jusqu'au")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "auteur en sourdine"
        verbose_name_plural = "auteurs en sourdine"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["user", "author"], name="unique_muted_author")
        ]

    def __str__(self):
        return f"{self.user} ne voit plus {self.author}"

class PostImage(models.Model):
    """Photo supplémentaire d'une publication (album, façon Facebook)."""

    post = models.ForeignKey(
        Post, on_delete=models.CASCADE, related_name="extra_images"
    )
    image = models.FileField("image", upload_to="posts/galerie/")
    order = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "photo de publication"
        verbose_name_plural = "photos de publication"
        ordering = ["order", "pk"]

    def __str__(self):
        return f"Photo de la publication {self.post_id}"

# Les trois modèles ci-dessous ne servent plus à rien depuis le retrait du
# sondage (24/12/2026). Ils restent déclarés uniquement pour que la migration
# générée automatiquement au déploiement garde exactement le même nom qu'avant
# et ne tente pas de recréer les tables PostImage (risque d'échec de build).
# Aucune vue, aucun formulaire et aucun gabarit ne les utilise.


class Poll(models.Model):
    post = models.OneToOneField(Post, on_delete=models.CASCADE, related_name="poll")
    question = models.CharField("question", max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "sondage (inutilisé)"
        verbose_name_plural = "sondages (inutilisés)"

    def __str__(self):
        return self.question

    @property
    def total_votes(self):
        return PollVote.objects.filter(poll=self).count()


class PollOption(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="options")
    text = models.CharField("réponse", max_length=80)
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = "réponse de sondage (inutilisée)"
        verbose_name_plural = "réponses de sondage (inutilisées)"
        ordering = ["order", "pk"]

    def __str__(self):
        return self.text


class PollVote(models.Model):
    poll = models.ForeignKey(Poll, on_delete=models.CASCADE, related_name="votes")
    option = models.ForeignKey(
        PollOption, on_delete=models.CASCADE, related_name="votes"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="poll_votes"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "vote de sondage (inutilisé)"
        verbose_name_plural = "votes de sondage (inutilisés)"
        constraints = [
            models.UniqueConstraint(fields=["poll", "user"], name="unique_vote_par_sondage")
        ]

    def __str__(self):
        return f"{self.user} → {self.option}"


class PostView(models.Model):
    """Vue d'une publication : une seule par personne et par jour.

    Sert au classement du Programme Créateurs (vues, commentaires, réactions).
    """

    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="views")
    viewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="post_views",
        verbose_name="lecteur",
    )
    day = models.DateField("jour", default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "vue de publication"
        verbose_name_plural = "vues de publication"
        constraints = [
            models.UniqueConstraint(fields=["post", "viewer", "day"], name="unique_post_view_day")
        ]
        indexes = [models.Index(fields=["day", "post"])]

    def __str__(self):
        return f"{self.viewer} a vu la publication {self.post_id} le {self.day}"
