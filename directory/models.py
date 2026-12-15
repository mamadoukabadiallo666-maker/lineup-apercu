from django.conf import settings
from django.db import models
from django.urls import reverse


class Page(models.Model):
    CATEGORY_CHOICES = [
        ("business", "Entreprise"),
        ("creator", "Créateur"),
        ("organization", "Organisation"),
        ("brand", "Marque"),
        ("place", "Lieu"),
    ]

    name = models.CharField("nom", max_length=120)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="business")
    description = models.TextField("description", max_length=2000, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pages"
    )
    avatar = models.FileField("photo", upload_to="pages/", blank=True)
    cover = models.FileField("couverture", upload_to="pages/covers/", blank=True)
    website = models.URLField("site web", blank=True)
    phone = models.CharField("téléphone", max_length=30, blank=True)
    city = models.CharField("ville", max_length=80, blank=True)
    verified = models.BooleanField("vérifiée", default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    followers = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="PageFollow", related_name="followed_pages"
    )

    class Meta:
        verbose_name = "page"
        verbose_name_plural = "pages"
        ordering = ["name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("page_detail", args=[self.pk])

    @property
    def initials(self):
        parts = [p for p in self.name.split() if p]
        return (parts[0][0] + parts[1][0]).upper() if len(parts) > 1 else self.name[:2].upper()


class PageFollow(models.Model):
    page = models.ForeignKey(Page, on_delete=models.CASCADE, related_name="follow_records")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="page_follows"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("page", "user")


class Event(models.Model):
    VISIBILITY_CHOICES = [("public", "Public"), ("private", "Privé")]

    title = models.CharField("titre", max_length=150)
    description = models.TextField("description", blank=True)
    place = models.CharField("lieu", max_length=150)
    starts_at = models.DateTimeField("début")
    ends_at = models.DateTimeField("fin", null=True, blank=True)
    cover = models.FileField("couverture", upload_to="events/", blank=True)
    visibility = models.CharField(max_length=10, choices=VISIBILITY_CHOICES, default="public")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="events"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    attendees = models.ManyToManyField(
        settings.AUTH_USER_MODEL, through="EventAttendee", related_name="events_attending"
    )

    class Meta:
        verbose_name = "événement"
        verbose_name_plural = "événements"
        ordering = ["starts_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("event_detail", args=[self.pk])


class EventAttendee(models.Model):
    STATUS_CHOICES = [
        ("going", "Participe"),
        ("interested", "Intéressé"),
        ("not_going", "Ne participe pas"),
    ]

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="attendee_records")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="event_attendances"
    )
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default="going")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("event", "user")


class Listing(models.Model):
    STATUS_CHOICES = [("active", "En vente"), ("sold", "Vendu")]

    title = models.CharField("titre", max_length=120)
    description = models.TextField("description", blank=True)
    price = models.DecimalField("prix", max_digits=12, decimal_places=2, default=0)
    currency = models.CharField("devise", max_length=5, default="GNF")
    category = models.CharField("catégorie", max_length=60, blank=True)
    location = models.CharField("localisation", max_length=100, blank=True)
    image = models.FileField("photo", upload_to="listings/", blank=True)
    seller = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="listings"
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "annonce"
        verbose_name_plural = "annonces"
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("listing_detail", args=[self.pk])
