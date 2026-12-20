from django.core.exceptions import ValidationError

MAX_SIZES = {"image": 8 * 1024 * 1024, "video": 60 * 1024 * 1024, "audio": 15 * 1024 * 1024}
MIME_TYPES = {
    "image": {"image/jpeg", "image/png", "image/gif", "image/webp"},
    "video": {"video/mp4", "video/webm", "video/quicktime", "video/3gpp"},
    "audio": {"audio/mpeg", "audio/mp4", "audio/ogg", "audio/webm", "audio/wav", "audio/x-wav", "audio/aac", "audio/3gpp"},
}
MIME_LABELS = {"image": "photo", "video": "vidéo", "audio": "note vocale"}


def validate_upload(upload, kind):
    """Vérifie le type réel annoncé et la taille d'un fichier envoyé."""
    if not upload:
        return upload
    if kind not in MAX_SIZES:
        raise ValidationError("Type de fichier non autorisé.")
    content_type = (getattr(upload, "content_type", "") or "").lower().split(";")[0].strip()
    if content_type not in MIME_TYPES[kind]:
        raise ValidationError(f"Format de {MIME_LABELS[kind]} non autorisé.")
    if upload.size > MAX_SIZES[kind]:
        limit = MAX_SIZES[kind] // (1024 * 1024)
        raise ValidationError(f"Le fichier dépasse la limite de {limit} Mo.")
    return upload
