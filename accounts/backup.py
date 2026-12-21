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
    # Brevo limite la taille d'un e-mail : on découpe la sauvegarde en parties.
    part_size = 6 * 1024 * 1024
    parts = [gz[i:i + part_size] for i in range(0, len(gz), part_size)] or [b""]
    total = len(parts)
    stamp = timezone.localtime().strftime("%d/%m/%Y à %H:%M")
    base = filename.replace(".json.gz", "")
    sent_parts = 0
    try:
        for index, part in enumerate(parts, 1):
            if total > 1:
                part_name = base + ".part" + str(index).zfill(2) + "de" + str(total).zfill(2) + ".txt"
                subject = "LineUp — sauvegarde automatique du " + stamp + " (partie " + str(index) + "/" + str(total) + ")"
            else:
                part_name = base + ".txt"
                subject = "LineUp — sauvegarde automatique du " + stamp
            body_lines = [
                "Bonjour,",
                "",
                "Voici la sauvegarde automatique de la base de données de LineUp.",
                "Taille totale compressée : " + str(max(1, round(len(gz) / 1024))) + " Ko.",
            ]
            if total > 1:
                body_lines.append(
                    "La sauvegarde est volumineuse : elle est envoyée en "
                    + str(total)
                    + " e-mails numérotés (parties 1 à "
                    + str(total)
                    + "). Conservez tous ces e-mails."
                )
            body_lines += [
                "Le fichier porte l'extension .txt car le service d'e-mail refuse les extensions .gz ; son contenu reste la sauvegarde compressée.",
                "",
                "Aucune action n'est nécessaire.",
                "",
                "— LineUp",
            ]
            message = EmailMessage(
                subject=subject,
                body="\n".join(body_lines),
                from_email=conf.get("from_email") or conf["username"],
                to=[conf["username"]],
            )
            message.attach(part_name, part, "application/gzip")
            message.send(fail_silently=False)
            sent_parts = index
        detail = "Envoyée à " + conf["username"]
        if total > 1:
            detail = str(total) + " parties envoyées à " + conf["username"]
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=len(gz),
            status="sent",
            detail=(detail + " (" + reason + ")")[:300],
        )
    except Exception as exc:
        return BackupRecord.objects.create(
            filename=filename,
            size_bytes=len(gz),
            status="failed",
            detail=(("Envoi interrompu à la partie " + str(sent_parts + 1) + "/" + str(total) + " : ") if total > 1 else "Envoi impossible : ")
            + str(exc)[:260],
        )


def maybe_run_daily_backup():
    """Lance une sauvegarde si la derniere date de plus de 20 heures."""
    from django.core.cache import cache

    from .models import BackupRecord

    lock_key = "lu-backup-lock-v2"
    try:
        if not cache.add(lock_key, 1, 1200):
            return None
    except Exception:
        pass
    try:
        last = BackupRecord.objects.filter(status="sent").order_by("-created_at").first()
        today = timezone.localtime().date()
        if last and timezone.localtime(last.created_at).date() == today:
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
    finally:
        try:
            cache.delete(lock_key)
        except Exception:
            pass
