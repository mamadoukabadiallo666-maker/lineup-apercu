"""Envoi d'e-mails via l'API HTTPS de Brevo (port 443).

Pourquoi Brevo : Render gratuit bloque les ports SMTP (25, 465, 587). L'API
Brevo passe par le web classique (HTTPS) et permet d'envoyer vers n'importe
quel destinataire depuis une adresse Gmail vérifiée, sans nom de domaine.

La clé API est chiffrée (Fernet) avec une clé dérivée du SECRET_KEY du serveur
avant d'être stockée en base. Sans configuration, aucun envoi n'est tenté.
"""
import base64
import hashlib
import json
import urllib.error
import urllib.request
from email.utils import parseaddr

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

BREVO_ENDPOINT = "https://api.brevo.com/v3/smtp/email"


def _fernet():
    from cryptography.fernet import Fernet

    key = base64.urlsafe_b64encode(hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_password(raw):
    raw = (raw or "").strip()
    if not raw:
        return ""
    return _fernet().encrypt(raw.encode("utf-8")).decode("ascii")


def decrypt_password(token):
    token = (token or "").strip()
    if not token:
        return ""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except Exception:
        return ""


def get_mail_config():
    """Retourne la configuration d'envoi active, ou None si absente ou illisible."""
    try:
        from accounts.models import MailSettings

        conf = MailSettings.objects.order_by("-pk").first()
    except Exception:
        return None
    if not conf or not conf.username or not conf.password_enc:
        return None
    api_key = decrypt_password(conf.password_enc)
    if not api_key:
        return None
    sender_email = parseaddr(conf.from_email or "")[1] or conf.username
    return {
        "username": conf.username,
        "api_key": api_key,
        "from_email": conf.from_email or conf.username,
        "sender_email": sender_email,
    }


class LineUpEmailBackend(BaseEmailBackend):
    """Backend Django : envoi par l'API HTTPS Brevo si configurée, sinon inactif."""

    def send_messages(self, email_messages):
        messages = list(email_messages or [])
        if not messages:
            return 0
        conf = get_mail_config()
        if not conf:
            return 0
        sent = 0
        for msg in messages:
            name, addr = parseaddr(msg.from_email or "")
            # Brevo exige une adresse expéditrice vérifiée : on garde celle du compte.
            sender_email = conf["username"]
            sender_name = name or "LineUp"
            payload = {
                "sender": {"email": sender_email, "name": sender_name[:70]},
                "to": [{"email": a} for a in (msg.to or []) if a],
                "subject": (msg.subject or "")[:250],
                "textContent": msg.body or "",
            }
            if getattr(msg, "cc", None):
                payload["cc"] = [{"email": a} for a in msg.cc if a]
            if getattr(msg, "bcc", None):
                payload["bcc"] = [{"email": a} for a in msg.bcc if a]
            for content, mimetype in getattr(msg, "alternatives", []) or []:
                if mimetype == "text/html":
                    payload["htmlContent"] = content
            attachments = []
            for fname, content, mimetype in getattr(msg, "attachments", []) or []:
                if isinstance(content, str):
                    content = content.encode("utf-8")
                attachments.append({"content": base64.b64encode(content).decode("ascii"), "name": fname})
            if attachments:
                payload["attachment"] = attachments[:20]
            req = urllib.request.Request(
                BREVO_ENDPOINT,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "api-key": conf["api_key"],
                    "content-type": "application/json",
                    "accept": "application/json",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    resp.read()
                sent += 1
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                try:
                    detail = json.loads(raw).get("message") or raw
                except Exception:
                    detail = raw
                raise RuntimeError("Brevo HTTP " + str(exc.code) + " : " + str(detail)[:300])
            except Exception as exc:
                raise RuntimeError(str(exc))
        return sent
