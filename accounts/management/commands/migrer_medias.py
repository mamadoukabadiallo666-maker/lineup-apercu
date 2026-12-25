from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError

from accounts.models import StoredFile


class Command(BaseCommand):
    help = "Copie les anciens médias stockés dans Neon vers le stockage externe (Supabase), puis libère la base."

    def add_arguments(self, parser):
        parser.add_argument("--limite", type=int, default=0, help="Nombre maximum de fichiers à copier (0 = tous).")

    def handle(self, *args, **options):
        if not getattr(settings, "S3_BUCKET_NAME", ""):
            raise CommandError("Stockage externe non configuré : ajoutez S3_BUCKET_NAME dans Render.")
        storage = storages["default"]
        qs = StoredFile.objects.all().order_by("id")
        limite = options["limite"]
        if limite > 0:
            qs = qs[:limite]
        total = qs.count()
        ok = 0
        echecs = 0
        self.stdout.write(f"{total} fichier(s) à copier...")
        for rec in qs.iterator(chunk_size=1):
            name = rec.name
            taille = rec.size or 0
            try:
                storage._save(name, ContentFile(bytes(rec.content), name=name))
                storage.connection.head_object(Bucket=storage.bucket_name, Key=name)
                StoredFile.objects.filter(pk=rec.pk).delete()
                ok += 1
                self.stdout.write(self.style.SUCCESS(f"OK {name} ({taille} octets)"))
            except Exception as exc:
                echecs += 1
                self.stderr.write(f"ECHEC {name} : {exc}")
        self.stdout.write(self.style.SUCCESS(f"Terminé : {ok} copié(s), {echecs} échec(s)."))
