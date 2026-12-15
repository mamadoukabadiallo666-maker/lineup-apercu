from django.conf import settings
from django.db import models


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
        following = Follow.objects.filter(follower=self.user).values_list(
            "following_id", flat=True
        )
        return Follow.objects.filter(
            follower_id__in=following, following=self.user
        ).select_related("follower", "follower__profile")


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


def are_friends(user_a, user_b):
    if not user_a.is_authenticated or not user_b:
        return False
    return (
        Follow.objects.filter(follower=user_a, following=user_b).exists()
        and Follow.objects.filter(follower=user_b, following=user_a).exists()
    )
