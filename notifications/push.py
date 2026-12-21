"""Envoi des notifications push via Firebase Cloud Messaging (API HTTP v1).

La cle du compte de service Firebase est stockee chiffree (Fernet) dans
PushSettings, saisie par l'administrateur dans LineUp. Sans cle, aucun envoi
n'est tente et l'application continue de fonctionner normalement.
"""
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from django.core.cache import cache

SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
TOKEN_URL = "https://oauth2.googleapis.com/token"


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def get_push_config():
    """Retourne le JSON du compte de service Firebase, ou None s'il est absent."""
    try:
        from config.mail_backend import decrypt_password

        from .models import PushSettings

        row = PushSettings.objects.order_by("-pk").first()
        if not row or not row.service_account_enc:
            return None
        raw = decrypt_password(row.service_account_enc)
        if not raw:
            return None
        info = json.loads(raw)
        if not isinstance(info, dict):
            return None
        if not info.get("client_email") or not info.get("private_key") or not info.get("project_id"):
            return None
        return info
    except Exception:
        return None


def _access_token(info):
    key = "lu-fcm-token:" + str(info.get("project_id") or "")[:80]
    token = cache.get(key)
    if token:
        return token
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {
        "iss": info["client_email"],
        "scope": SCOPE,
        "aud": TOKEN_URL,
        "iat": now,
        "exp": now + 3600,
    }
    unsigned = (
        _b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
        + "."
        + _b64url(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    )
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding

    private_key = serialization.load_pem_private_key(info["private_key"].encode("utf-8"), password=None)
    signature = private_key.sign(unsigned.encode("ascii"), padding.PKCS1v15(), hashes.SHA256())
    assertion = unsigned + "." + _b64url(signature)
    body = urllib.parse.urlencode(
        {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": assertion}
    ).encode("utf-8")
    req = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    token = data.get("access_token") or ""
    if token:
        cache.set(key, token, 3000)
    return token


def send_push(tokens, title, body, url="", kind="system"):
    """Envoie une notification aux jetons fournis. Retourne le nombre envoye."""
    conf = get_push_config()
    if not conf:
        return 0
    unique = [t for t in dict.fromkeys(tokens or []) if t]
    if not unique:
        return 0
    try:
        access = _access_token(conf)
    except Exception:
        return 0
    if not access:
        return 0
    endpoint = "https://fcm.googleapis.com/v1/projects/" + str(conf["project_id"]) + "/messages:send"
    sent = 0
    for token in unique:
        payload = {
            "message": {
                "token": token,
                "notification": {"title": (title or "LineUp")[:120], "body": (body or "")[:400]},
                "data": {"url": str(url or "")[:255], "kind": str(kind or "system")[:20]},
                "android": {
                    "priority": "HIGH",
                    "notification": {
                        "channel_id": "lineup_alerts_v2",
                        "sound": "default",
                    },
                },
            }
        }
        req = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": "Bearer " + access, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                resp.read()
            sent += 1
        except urllib.error.HTTPError as exc:
            if exc.code in (400, 404, 410):
                try:
                    from .models import DeviceToken

                    DeviceToken.objects.filter(token=token).delete()
                except Exception:
                    pass
        except Exception:
            pass
    return sent


def push_for_notification(notif):
    """Pousse la notification LineUp sur les appareils de son destinataire."""
    try:
        from .models import DeviceToken

        tokens = list(DeviceToken.objects.filter(user_id=notif.recipient_id).values_list("token", flat=True))
        if not tokens:
            return 0
        return send_push(tokens, "LineUp", notif.text or "Nouvelle notification", url=notif.url or "", kind=notif.kind or "system")
    except Exception:
        return 0
