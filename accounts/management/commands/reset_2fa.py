from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Desactive la double authentification d'un compte (telephone perdu)."

    def add_arguments(self, parser):
        parser.add_argument("username", help="Nom d'utilisateur du compte a deverrouiller")

    def handle(self, *args, **options):
        User = get_user_model()
        username = options["username"]
        user = User.objects.filter(username=username).first()
        if not user:
            self.stderr.write("Compte introuvable : " + username)
            return
        profile = getattr(user, "profile", None)
        if profile is None:
            self.stdout.write("Ce compte n'a pas de double authentification active.")
            return
        profile.totp_secret = ""
        profile.totp_enabled = False
        profile.totp_confirmed_at = None
        profile.totp_last_step = None
        profile.totp_backup_codes = ""
        profile.save(update_fields=[
            "totp_secret", "totp_enabled", "totp_confirmed_at", "totp_last_step", "totp_backup_codes",
        ])
        self.stdout.write("Double authentification desactivee pour " + username)
        self.stdout.write("Reconnectez-vous : un nouveau QR code vous sera propose.")
