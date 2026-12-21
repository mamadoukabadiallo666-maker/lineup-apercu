"""Sauvegarde quotidienne de la base LineUp, envoyee par e-mail a l'administrateur.

Le contenu complet de la base (comptes, messages, publications, fichiers et
medias stockes en base) est exporte en JSON puis compresse en .json.gz et
envoye sur l'adresse Gmail de l'administrateur via Brevo.
"""
import gzip
import os
import tempfile
from datetime import timedelta

from django.core.mail import EmailMessage
from django.utils import timezone

EXCLUDED_APPS = ["contenttypes", "auth.permission", "sessions", "admin"]
MAX_ATTACHMENT = 7 * 1024 * 1024  # 7 Mo compresses environ


def make_backup():
    """Retourne (taille_json, contenu_gzip) de la base complete."""
    from django.core.management import call_command

    fd, path = tempfile.mkstemp(suffix=".json", prefix="lineup-backup-")
    os.close(fd)
    try:
        with open(path, "w", encoding="utf-8") as handle:
            call_command("dumpdata", exclude=EXCLUDED_APPS, stdout=handle, verbosity=0)
        json_size = os.path.getsize(path)
        with open(path, "rb") as handle:
            raw = handle.read()
        return json_size, gzip.compress(raw, compresslevel=6)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def run_backup(reason="auto"):
    from config.mail_backend import get_mail_config

    from .models import BackupRecord

    filename = "lineup-backup-" + timezone.localtime().strftime("%Y%m%d-%H%M") + ".json.gz"
    conf = get_mail_config()
    if not conf:
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=0,
            status="failed",
            detail="Envoi d'e-mails non configuré : impossible d'envoyer la sauvegarde.",
        )
    try:
        json_size, gz = make_backup()
    except Exception as exc:
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=0,
            status="failed",
            detail=("Sauvegarde impossible : " + str(exc))[:300],
        )
    if len(gz) > MAX_ATTACHMENT:
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=len(gz),
            status="failed",
            detail="Sauvegarde trop volumineuse pour un e-mail ("
            + str(round(len(gz) / 1048576, 1))
            + " Mo compressés, limite 7 Mo).",
        )
    try:
        message = EmailMessage(
            subject="LineUp — sauvegarde automatique du "
            + timezone.localtime().strftime("%d/%m/%Y à %H:%M"),
            body=(
                "Bonjour,\n\nVoici la sauvegarde automatique de la base de données de LineUp "
                "(fichier .json.gz à conserver).\n\n"
                "Taille compressée : "
                + str(max(1, round(len(gz) / 1024)))
                + " Ko (données brutes : "
                + str(max(1, round(json_size / 1024)))
                + " Ko).\n\n"
                "Aucune action n'est nécessaire.\n\n— LineUp"
            ),
            from_email=conf.get("from_email") or conf["username"],
            to=[conf["username"]],
        )
        message.attach(filename, gz, "application/gzip")
        message.send(fail_silently=False)
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=len(gz),
            status="sent",
            detail="Envoyée à " + conf["username"] + " (" + reason + ")",
        )
    except Exception as exc:
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=len(gz),
            status="failed",
            detail=("Envoi impossible : " + str(exc))[:300],
        )


def maybe_run_daily_backup():
    """Lance une sauvegarde si la derniere date de plus de 20 heures."""
    from django.core.cache import cache

    from .models import BackupRecord

    try:
        if not cache.add("lu-backup-lock", 1, 1800):
            return None
    except Exception:
        pass
    try:
        last = BackupRecord.objects.filter(status="sent").order_by("-created_at").first()
        if last and timezone.now() - last.created_at < timedelta(hours=20):
            return None
        result = run_backup(reason="auto")
        try:
            cache.delete("lu-backup-error")
        except Exception:
            pass
        return result
    except Exception as exc:
        try:
            cache.set("lu-backup-error", (type(exc).__name__ + ": " + str(exc))[:300], 86400)
        except Exception:
            pass
        return None
