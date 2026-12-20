"""Désactive les comptes de démonstration créés avec un mot de passe connu."""
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

DEMO_USERNAMES = ("amina", "moussa", "fatou")


class Command(BaseCommand):
    help = "Désactive les comptes de démonstration publics (amina, moussa, fatou)."

    def handle(self, *args, **options):
        changed = []
        for username in DEMO_USERNAMES:
            user = User.objects.filter(username=username, is_superuser=False).first()
            if not user:
                continue
            if user.is_active or user.has_usable_password():
                user.set_unusable_password()
                user.is_active = False
                user.save(update_fields=["password", "is_active"])
                changed.append(username)
        if changed:
            self.stdout.write(self.style.SUCCESS("Comptes de démo désactivés : " + ", ".join(changed)))
        else:
            self.stdout.write("Aucun compte de démo actif à désactiver.")
