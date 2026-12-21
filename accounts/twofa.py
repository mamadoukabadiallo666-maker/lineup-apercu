"""Double authentification LineUp (TOTP, norme RFC 6238).

Fonctionne avec Google Authenticator, Microsoft Authenticator, Authy, etc.
Aucune dépendance obligatoire : le QR code utilise qrcode s'il est installé,
sinon la clé s'affiche en saisie manuelle.
"""
import base64
import hashlib
import hmac
import hashlib
import json
import os
import secrets
import struct
import time
from urllib.parse import quote

STEP_SECONDS = 30
DIGITS = 6


def generate_secret():
    """Clé aléatoire de 160 bits encodée en base32 (sans remplissage)."""
    return base64.b32encode(os.urandom(20)).decode("ascii").rstrip("=")


def _key(secret):
    cleaned = (secret or "").strip().upper().replace(" ", "")
    cleaned += "=" * ((8 - len(cleaned) % 8) % 8)
    return base64.b32decode(cleaned, casefold=True)


def code_at(secret, step):
    digest = hmac.new(_key(secret), struct.pack(">Q", int(step)), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF) % (10 ** DIGITS)
    return str(value).zfill(DIGITS)


def current_step(now=None):
    return int((time.time() if now is None else now) // STEP_SECONDS)


def verify_code(secret, code, last_step=None, window=1):
    """Retourne le pas de temps validé, ou None si le code est faux/déjà utilisé."""
    cleaned = "".join(ch for ch in (code or "") if ch.isdigit())
    if len(cleaned) != DIGITS or not secret:
        return None
    step = current_step()
    deltas = (-window, 0, window) if window else (0,)
    for delta in deltas:
        candidate = step + delta
        if last_step and candidate <= int(last_step):
            continue
        try:
            expected = code_at(secret, candidate)
        except Exception:
            return None
        if hmac.compare_digest(expected, cleaned):
            return candidate
    return None


def provisioning_uri(secret, account_name):
    label = quote("LineUp:" + (account_name or "admin"), safe="")
    return (
        "otpauth://totp/" + label + "?secret=" + (secret or "")
        + "&issuer=LineUp&algorithm=SHA1&digits=6&period=30"
    )


def pretty_secret(secret):
    raw = secret or ""
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def qr_data_uri(uri):
    """QR code SVG en data URI, ou chaine vide si la bibliothèque qrcode manque."""
    try:
        from io import BytesIO

        import qrcode
        import qrcode.image.svg

        image = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
        buffer = BytesIO()
        image.save(buffer)
        return "data:image/svg+xml;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        return ""


BACKUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def generate_backup_codes(count=8):
    """Codes de secours à usage unique, au format XXXX-XXXX."""
    codes = []
    for _ in range(count):
        raw = "".join(secrets.choice(BACKUP_ALPHABET) for _ in range(8))
        codes.append(raw[:4] + "-" + raw[4:])
    return codes


def normalize_backup(code):
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def hash_backup_codes(codes):
    """Empreintes SHA-256 des codes de secours (les codes en clair ne sont jamais stockés)."""
    return json.dumps([
        hashlib.sha256(normalize_backup(code).encode("utf-8")).hexdigest()
        for code in (codes or [])
    ])


def consume_backup_code(stored_json, code):
    """Retourne (liste restante en JSON, True) si le code de secours était valide."""
    normalized = normalize_backup(code)
    if len(normalized) != 8:
        return stored_json, False
    try:
        stored = json.loads(stored_json or "[]")
    except Exception:
        stored = []
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    if digest in stored:
        stored.remove(digest)
        return json.dumps(stored), True
    return stored_json, False
