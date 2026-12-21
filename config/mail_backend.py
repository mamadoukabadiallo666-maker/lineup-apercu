"""Envoi d'e-mails : configuration saisie dans l'administration de LineUp.

Le mot de passe d'application Google est chiffré (Fernet) avec une clé dérivée
du SECRET_KEY du serveur avant d'être stocké en base. Sans configuration,
aucun envoi n'est tenté et l'application continue de fonctionner normalement.
"""
import base64
import hashlib

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend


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
    password = decrypt_password(conf.password_enc)
    if not password:
        return None
    return {
        "host": conf.host or "smtp.gmail.com",
        "port": int(conf.port or 587),
        "username": conf.username,
        "password": password,
        "from_email": conf.from_email or conf.username,
    }


class LineUpEmailBackend(BaseEmailBackend):
    """Backend Django : SMTP Gmail si configuré, sinon silencieusement inactif."""

    def send_messages(self, email_messages):
        messages = list(email_messages or [])
        if not messages:
            return 0
        conf = get_mail_config()
        if not conf:
            return 0
        from django.core.mail.backends.smtp import EmailBackend as SMTPBackend

        backend = SMTPBackend(
            host=conf["host"],
            port=conf["port"],
            username=conf["username"],
            password=conf["password"],
            use_tls=True,
            timeout=getattr(settings, "EMAIL_TIMEOUT", 15),
            fail_silently=False,
        )
        return backend.send_messages(messages)
