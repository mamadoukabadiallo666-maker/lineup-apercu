from django.conf import settings
from django.db import models
from django.utils import timezone


class Profile(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile"
    )
    display_name = models.CharField("nom affiché", max_length=60, blank=True)
    bio = models.CharField("bio", max_length=280, blank=True)
    avatar = models.FileField("photo de profil", upload_to="avatars/", blank=True)
    cover = models.FileField("couverture", upload_to="covers/", blank=True)
    city = models.CharField("ville", max_length=80, blank=True)
    website = models.URLField("site web", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "profil"
        verbose_name_plural = "profils"

    def __str__(self):
        return self.name

    @property
    def name(self):
        return self.display_name or self.user.get_full_name() or self.user.username

    @property
    def initials(self):
        parts = [p for p in self.name.replace("_", " ").split() if p]
        if not parts:
            return "?"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()

    def get_absolute_url(self):
        from django.urls import reverse

        return reverse("profile", args=[self.user.username])

    def friends(self):
        from django.contrib.auth.models import User

        return User.objects.filter(pk__in=friend_ids(self.user)).select_related("profile")


class Follow(models.Model):
    follower = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="following",
    )
    following = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="followers",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "abonnement"
        verbose_name_plural = "abonnements"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["follower", "following"], name="unique_follow"),
            models.CheckConstraint(
                check=~models.Q(follower=models.F("following")), name="no_self_follow"
            ),
        ]

    def __str__(self):
        return f"{self.follower} suit {self.following}"


class Friendship(models.Model):
    """Demande d'ami : en attente, puis acceptée (ou supprimée si refusée)."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    STATUS_CHOICES = [(PENDING, "En attente"), (ACCEPTED, "Acceptée")]

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_friend_requests",
        verbose_name="demandeur",
    )
    addressee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_friend_requests",
        verbose_name="destinataire",
    )
    status = models.CharField("statut", max_length=10, choices=STATUS_CHOICES, default=PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "amitié"
        verbose_name_plural = "amitiés"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["requester", "addressee"], name="unique_friend_request"
            ),
            models.CheckConstraint(
                check=~models.Q(requester=models.F("addressee")), name="no_self_friend"
            ),
        ]

    def __str__(self):
        return f"{self.requester} → {self.addressee} ({self.status})"

    def accept(self):
        self.status = self.ACCEPTED
        self.accepted_at = timezone.now()
        self.save(update_fields=["status", "accepted_at"])


def friendship_between(user_a, user_b):
    if not user_a or not user_b or not getattr(user_a, "is_authenticated", False):
        return None
    if user_a == user_b:
        return None
    return Friendship.objects.filter(
        models.Q(requester=user_a, addressee=user_b)
        | models.Q(requester=user_b, addressee=user_a)
    ).first()


def are_friends(user_a, user_b):
    if not getattr(user_a, "is_authenticated", False) or not user_b:
        return False
    if user_a == user_b:
        return False
    return Friendship.objects.filter(status=Friendship.ACCEPTED).filter(
        models.Q(requester=user_a, addressee=user_b)
        | models.Q(requester=user_b, addressee=user_a)
    ).exists()


def friend_ids(user):
    if not getattr(user, "is_authenticated", False):
        return []
    sent = Friendship.objects.filter(
        requester=user, status=Friendship.ACCEPTED
    ).values_list("addressee_id", flat=True)
    received = Friendship.objects.filter(
        addressee=user, status=Friendship.ACCEPTED
    ).values_list("requester_id", flat=True)
    return list(set(list(sent) + list(received)))
