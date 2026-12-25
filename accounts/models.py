from datetime import timedelta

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
    last_seen = models.DateTimeField("vu pour la dernière fois", null=True, blank=True, editable=False)
    theme = models.CharField("thème", max_length=10, default="dark")
    language = models.CharField("langue de l'interface", max_length=12, default="fr")
    data_saver = models.BooleanField("économiser les données mobiles", default=True)
    country = models.CharField("pays (code ISO)", max_length=2, blank=True, default="")
    country_name = models.CharField("pays", max_length=80, blank=True, default="")
    geo_city = models.CharField("ville détectée", max_length=80, blank=True, default="")
    geo_lat = models.FloatField("latitude", null=True, blank=True)
    geo_lon = models.FloatField("longitude", null=True, blank=True)
    geo_accuracy = models.FloatField("précision de la position (m)", null=True, blank=True)
    geo_source = models.CharField("source de la position", max_length=10, blank=True, default="")
    geo_updated = models.DateTimeField("position mise à jour le", null=True, blank=True)
    totp_secret = models.CharField("clé double authentification", max_length=64, blank=True, default="")
    totp_enabled = models.BooleanField("double authentification active", default=False)
    totp_confirmed_at = models.DateTimeField("2FA activée le", null=True, blank=True)
    totp_last_step = models.BigIntegerField("dernier code 2FA utilisé", null=True, blank=True)
    totp_backup_codes = models.TextField("codes de secours (empreintes)", blank=True, default="")

    class Meta:
        verbose_name = "profil"
        verbose_name_plural = "profils"

    def __str__(self):
        return self.name

    @property
    def is_online(self):
        """En ligne si le compte a donné signe de vie depuis moins de 2 minutes."""
        return bool(self.last_seen and timezone.now() - self.last_seen <= timedelta(minutes=2))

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


class Block(models.Model):
    """Blocage : la personne bloquée ne peut plus écrire, appeler ni voir le profil."""

    blocker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocks_made",
        verbose_name="bloqueur",
    )
    blocked = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="blocks_received",
        verbose_name="personne bloquée",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "blocage"
        verbose_name_plural = "blocages"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["blocker", "blocked"], name="unique_block"),
            models.CheckConstraint(
                check=~models.Q(blocker=models.F("blocked")), name="no_self_block"
            ),
        ]

    def __str__(self):
        return f"{self.blocker} bloque {self.blocked}"


class Report(models.Model):
    REASON_CHOICES = [
        ("harcelement", "Harcelement ou intimidation"),
        ("spam", "Spam ou arnaque"),
        ("faux_compte", "Faux compte ou usurpation d'identité"),
        ("contenu", "Contenu inapproprié"),
        ("autre", "Autre"),
    ]

    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reports_made",
        verbose_name="auteur du signalement",
    )
    target = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="reports_received",
        verbose_name="personne signalée",
    )
    reason = models.CharField("motif", max_length=20, choices=REASON_CHOICES, default="autre")
    details = models.TextField("details", blank=True, max_length=1000)
    created_at = models.DateTimeField(auto_now_add=True)
    treated = models.BooleanField("traite", default=False)

    class Meta:
        verbose_name = "signalement"
        verbose_name_plural = "signalements"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.reporter} signale {self.target} ({self.get_reason_display()})"


def blocked_user_ids(user):
    """Tous les comptes bloqués par l'utilisateur ou qui l'ont bloqué."""
    if not getattr(user, "is_authenticated", False):
        return set()
    made = set(Block.objects.filter(blocker=user).values_list("blocked_id", flat=True))
    received = set(Block.objects.filter(blocked=user).values_list("blocker_id", flat=True))
    return made | received


def is_blocked_between(user_a, user_b):
    if not getattr(user_a, "is_authenticated", False) or not user_b:
        return False
    if user_a.pk == user_b.pk:
        return False
    return Block.objects.filter(
        models.Q(blocker=user_a, blocked=user_b) | models.Q(blocker=user_b, blocked=user_a)
    ).exists()


class StoredFile(models.Model):
    """Fichier média conservé dans la base PostgreSQL (photos, vidéos, audios)."""

    name = models.CharField("chemin", max_length=500, unique=True)
    content = models.BinaryField("contenu")
    content_type = models.CharField("type", max_length=120, blank=True)
    size = models.PositiveBigIntegerField("taille", default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "fichier média"
        verbose_name_plural = "fichiers médias"

    def __str__(self):
        return self.name


class DailyActivity(models.Model):
    """Une ligne par utilisateur et par jour : sert à compter les actifs jour après jour."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="daily_activity",
        verbose_name="utilisateur",
    )
    day = models.DateField("jour", db_index=True)

    class Meta:
        verbose_name = "activité quotidienne"
        verbose_name_plural = "activités quotidiennes"
        ordering = ["-day"]
        constraints = [
            models.UniqueConstraint(fields=["user", "day"], name="unique_daily_activity")
        ]

    def __str__(self):
        return f"{self.user} · {self.day}"


class MailSettings(models.Model):
    """Configuration d'envoi des e-mails, saisie par l'administrateur dans LineUp.

    Une seule ligne est utilisée. Le mot de passe d'application est stocké chiffré
    (voir config/mail_backend.py) et n'est jamais réaffiché.
    """

    host = models.CharField("serveur", max_length=120, default="smtp.gmail.com")
    port = models.PositiveIntegerField("port", default=587)
    username = models.CharField("adresse d'envoi", max_length=254, blank=True, default="")
    password_enc = models.TextField("mot de passe chiffré", blank=True, default="")
    from_email = models.CharField("expéditeur affiché", max_length=254, blank=True, default="")
    updated_at = models.DateTimeField("mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "configuration e-mail"
        verbose_name_plural = "configuration e-mail"

    def __str__(self):
        return self.username or "Configuration e-mail (incomplète)"


class BackupRecord(models.Model):
    """Journal des sauvegardes automatiques ou manuelles de la base."""

    filename = models.CharField("fichier", max_length=160)
    size_bytes = models.PositiveBigIntegerField("taille (octets)", default=0)
    status = models.CharField("statut", max_length=12, default="sent")
    detail = models.CharField("détail", max_length=300, blank=True, default="")
    created_at = models.DateTimeField("date", auto_now_add=True)

    class Meta:
        verbose_name = "sauvegarde de la base"
        verbose_name_plural = "sauvegardes de la base"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.filename} · {self.status}"


class SecurityEvent(models.Model):
    """Journal des incidents de sécurité détectés par le bouclier de LineUp."""

    LEVEL_CHOICES = [
        ("info", "Information"),
        ("warning", "Alerte"),
        ("critical", "Critique"),
    ]
    kind = models.CharField("type", max_length=40, db_index=True)
    level = models.CharField("gravite", max_length=10, choices=LEVEL_CHOICES, default="warning")
    ip = models.CharField("adresse IP source", max_length=64, blank=True, default="", db_index=True)
    country = models.CharField("pays", max_length=80, blank=True, default="")
    city = models.CharField("ville", max_length=80, blank=True, default="")
    path = models.CharField("adresse demandee", max_length=255, blank=True, default="")
    username = models.CharField("compte vise", max_length=150, blank=True, default="")
    user_agent = models.CharField("appareil", max_length=255, blank=True, default="")
    detail = models.CharField("detail", max_length=300, blank=True, default="")
    action = models.CharField("defense automatique", max_length=160, blank=True, default="")
    blocked = models.BooleanField("adresse bloquee", default=False)
    acknowledged = models.BooleanField("traité par l'administrateur", default=False)
    acknowledged_at = models.DateTimeField("traité le", null=True, blank=True)
    created_at = models.DateTimeField("date", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "incident de securite"
        verbose_name_plural = "incidents de securite"
        ordering = ["-created_at"]

    def __str__(self):
        return self.kind + " · " + (self.ip or "source inconnue")


class BlockedIP(models.Model):
    """Adresse bloque par le bouclier (attaque detectee ou decision de l'administrateur)."""

    ip = models.CharField("adresse IP", max_length=64, unique=True)
    reason = models.CharField("raison", max_length=200, blank=True, default="")
    hits = models.PositiveIntegerField("nombre de blocages", default=1)
    permanent = models.BooleanField("blocage definitif", default=False)
    blocked_until = models.DateTimeField("bloque jusqu'a", null=True, blank=True)
    created_at = models.DateTimeField("depuis", auto_now_add=True)

    class Meta:
        verbose_name = "adresse bloquee"
        verbose_name_plural = "adresses bloquees"
        ordering = ["-created_at"]

    def __str__(self):
        return self.ip


class MonitorEvent(models.Model):
    """Journal de surveillance : erreurs serveur, pages lentes, actions administration."""

    KIND_CHOICES = [
        ("error", "Erreur serveur"),
        ("slow", "Page lente"),
        ("action", "Action administrateur"),
    ]
    kind = models.CharField("type", max_length=12, choices=KIND_CHOICES, db_index=True)
    path = models.CharField("adresse", max_length=255, blank=True, default="")
    method = models.CharField("méthode", max_length=8, blank=True, default="")
    status_code = models.IntegerField("code de réponse", null=True, blank=True)
    duration_ms = models.IntegerField("durée (ms)", null=True, blank=True)
    actor = models.CharField("administrateur", max_length=150, blank=True, default="")
    ip = models.CharField("adresse IP", max_length=64, blank=True, default="")
    message = models.CharField("résumé", max_length=300, blank=True, default="")
    detail = models.TextField("détail", blank=True, default="")
    resolved = models.BooleanField("traité", default=False)
    created_at = models.DateTimeField("date", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "événement de surveillance"
        verbose_name_plural = "événements de surveillance"
        ordering = ["-created_at"]

    def __str__(self):
        return self.kind + " · " + (self.path or "—")


class MonitorSetting(models.Model):
    """Réglage simple de surveillance (mode urgence, etc.)."""

    key = models.CharField("clé", max_length=80, unique=True)
    value = models.TextField("valeur", blank=True, default="")
    updated_at = models.DateTimeField("mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "réglage de surveillance"
        verbose_name_plural = "réglages de surveillance"

    def __str__(self):
        return self.key


class ServiceSample(models.Model):
    """Relevé régulier de la santé de LineUp : disponibilité, latence, taille de la base."""

    ok = models.BooleanField("en ligne", default=True)
    latency_ms = models.IntegerField("latence (ms)", null=True, blank=True)
    db_bytes = models.BigIntegerField("taille de la base (octets)", null=True, blank=True)
    created_at = models.DateTimeField("date", auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "relevé de service"
        verbose_name_plural = "relevés de service"
        ordering = ["-created_at"]

    def __str__(self):
        return self.created_at.isoformat()


class MediaSettings(models.Model):
    """Réglages du stockage externe des médias (Supabase Storage), saisis dans LineUp."""

    bucket = models.CharField("nom du stockage", max_length=120, default="lineup-media")
    endpoint = models.CharField(
        "adresse technique", max_length=300,
        default="https://ssnojgigqnegttxwifykm.storage.supabase.co/storage/v1/s3",
    )
    region = models.CharField("région", max_length=60, default="eu-central-1")
    public_domain = models.CharField(
        "adresse publique", max_length=300,
        default="ssnojgigqnegttxwifykm.supabase.co/storage/v1/object/public/lineup-media",
    )
    access_key_id = models.CharField("identifiant de clé", max_length=200, blank=True, default="")
    secret_enc = models.TextField("clé secrète chiffrée", blank=True, default="")
    updated_at = models.DateTimeField("mis à jour le", auto_now=True)

    class Meta:
        verbose_name = "configuration du stockage"
        verbose_name_plural = "configuration du stockage"

    def __str__(self):
        return self.bucket or "Stockage (incomplet)"
