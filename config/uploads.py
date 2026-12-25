from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
import io
import mimetypes
import os

MAX_SIZES = {"image": 25 * 1024 * 1024, "video": 120 * 1024 * 1024, "audio": 15 * 1024 * 1024, "document": 20 * 1024 * 1024}
PHOTO_ACCEPT = "image/*,.heic,.heif,.avif,.jfif,.bmp,.tif,.tiff,.svg,.dng,.cr2,.cr3,.nef,.arw,.raf"

# Formats photo acceptés : photos classiques, téléphone et formats récents.
IMAGE_EXTENSIONS = {
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "jpe": "image/jpeg",
    "jfif": "image/jpeg",
    "pjpeg": "image/jpeg",
    "pjp": "image/jpeg",
    "png": "image/png",
    "apng": "image/apng",
    "gif": "image/gif",
    "webp": "image/webp",
    "bmp": "image/bmp",
    "dib": "image/bmp",
    "tif": "image/tiff",
    "tiff": "image/tiff",
    "heic": "image/heic",
    "heif": "image/heif",
    "hif": "image/heif",
    "avif": "image/avif",
    "avifs": "image/avif",
    "jxl": "image/jxl",
    "jp2": "image/jp2",
    "j2k": "image/jp2",
    "jpf": "image/jpx",
    "jpx": "image/jpx",
    "ico": "image/x-icon",
    "cur": "image/x-icon",
    "svg": "image/svg+xml",
    "svgz": "image/svg+xml",
    "psd": "image/vnd.adobe.photoshop",
    "dng": "image/x-adobe-dng",
    "cr2": "image/x-canon-cr2",
    "cr3": "image/x-canon-cr3",
    "nef": "image/x-nikon-nef",
    "arw": "image/x-sony-arw",
    "raf": "image/x-fuji-raf",
    "rw2": "image/x-panasonic-rw2",
    "orf": "image/x-olympus-orf",
    "pef": "image/x-pentax-pef",
    "srw": "image/x-samsung-srw",
    "exr": "image/x-exr",
    "hdr": "image/vnd.radiance",
    "tga": "image/x-tga",
    "pcx": "image/x-pcx",
    "ppm": "image/x-portable-pixmap",
    "pgm": "image/x-portable-graymap",
    "pbm": "image/x-portable-bitmap",
}

MIME_TYPES = {
    "image": set(IMAGE_EXTENSIONS.values()) | {"image/jpg", "image/pjpeg", "image/x-png", "image/x-bmp", "image/x-ms-bmp", "image/x-tiff", "image/heic-sequence", "image/heif-sequence"},
    "video": {"video/mp4", "video/webm", "video/quicktime", "video/3gpp", "video/x-matroska"},
    "audio": {"audio/mpeg", "audio/mp4", "audio/ogg", "audio/webm", "audio/wav", "audio/x-wav", "audio/aac", "audio/3gpp"},
    "document": {
        "application/pdf",
        "application/msword",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/vnd.ms-excel",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-powerpoint",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet",
        "application/vnd.oasis.opendocument.presentation",
        "text/plain",
        "text/csv",
        "application/rtf",
        "text/rtf",
        "application/zip",
        "application/x-zip-compressed",
        "application/x-rar-compressed",
        "application/vnd.rar",
        "application/x-7z-compressed",
        "application/octet-stream",
    },
}
MIME_LABELS = {"image": "photo", "video": "vidéo", "audio": "note vocale", "document": "document"}


def _extension(upload):
    return os.path.splitext(getattr(upload, "name", "") or "")[1].lower().lstrip(".")


def _sniff_image(upload):
    """Reconnaît les principaux formats photo à partir de leur signature réelle."""
    try:
        position = upload.tell()
    except Exception:
        position = 0
    try:
        upload.seek(0)
        head = upload.read(512)
        upload.seek(position)
    except Exception:
        return ""
    if not head:
        return ""
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"GIF87a") or head.startswith(b"GIF89a"):
        return "image/gif"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"BM"):
        return "image/bmp"
    if head.startswith(b"II*\x00") or head.startswith(b"MM\x00*"):
        return "image/tiff"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        brand = head[8:12].decode("ascii", "ignore").lower()
        if brand in ("avif", "avis"):
            return "image/avif"
        if brand in ("heic", "heix", "hevc", "hevx", "heim", "heis", "hevm", "hevs"):
            return "image/heic"
        if brand in ("mif1", "msf1"):
            return "image/heif"
        if brand == "jxl ":
            return "image/jxl"
    if head.startswith(b"\x00\x00\x01\x00"):
        return "image/x-icon"
    if head.startswith(b"8BPS"):
        return "image/vnd.adobe.photoshop"
    if head.startswith(b"\xff\x0a"):
        return "image/jxl"
    low = head.lstrip().lower()
    if low.startswith(b"<svg") or (low.startswith(b"<?xml") and b"<svg" in low):
        return "image/svg+xml"
    return ""


def detect_image_type(upload):
    """Retourne le type image normalisé, même si le navigateur envoie octet-stream ou vide."""
    if not upload or not isinstance(upload, UploadedFile):
        return ""
    ext = _extension(upload)
    by_ext = IMAGE_EXTENSIONS.get(ext, "")
    guessed = (mimetypes.guess_type(getattr(upload, "name", "") or "")[0] or "").lower()
    announced = (getattr(upload, "content_type", "") or "").lower().split(";")[0].strip()
    sniffed = _sniff_image(upload)
    if announced.startswith("image/"):
        return by_ext or sniffed or announced
    if by_ext:
        return by_ext
    if sniffed:
        return sniffed
    if guessed.startswith("image/"):
        return guessed
    return ""


def validate_upload(upload, kind):
    """Vérifie le type réel annoncé et la taille d'un fichier envoyé."""
    # Un fichier déjà enregistré (FieldFile) n'est pas un nouvel envoi : on ne le revalide pas.
    if not upload or not isinstance(upload, UploadedFile):
        return upload
    if kind not in MAX_SIZES:
        raise ValidationError("Type de fichier non autorisé.")
    if kind == "image":
        detected = detect_image_type(upload)
        if not detected:
            raise ValidationError("Format de photo non autorisé.")
        # Normalise le type pour le stockage et l'affichage dans le navigateur.
        try:
            upload.content_type = detected
        except Exception:
            pass
    else:
        content_type = (getattr(upload, "content_type", "") or "").lower().split(";")[0].strip()
        if content_type not in MIME_TYPES[kind]:
            raise ValidationError(f"Format de {MIME_LABELS[kind]} non autorisé.")
    if upload.size > MAX_SIZES[kind]:
        limit = MAX_SIZES[kind] // (1024 * 1024)
        raise ValidationError(f"Le fichier dépasse la limite de {limit} Mo.")
    if kind == "image":
        upload = shrink_photo(upload)
    return upload


def shrink_photo(upload):
    """Allège une photo trop lourde avant l'enregistrement : 1600 pixels de côté
    au maximum, JPEG qualité 82. En cas de souci, la photo d'origine est gardée."""
    try:
        from PIL import Image, ImageOps
    except Exception:
        return upload
    try:
        size = int(getattr(upload, "size", 0) or 0)
    except Exception:
        size = 0
    if size <= 400 * 1024:
        return upload
    name = getattr(upload, "name", "") or "photo.jpg"
    ext = os.path.splitext(name)[1].lower()
    if ext not in (".jpg", ".jpeg", ".jpe", ".jfif", ".pjpeg", ".pjp", ".png", ".apng", ".webp"):
        return upload
    try:
        from django.core.files.base import ContentFile
        from django.core.files.uploadedfile import UploadedFile

        upload.seek(0)
        image = Image.open(upload)
        image.load()
        image = ImageOps.exif_transpose(image)
        width, height = image.size
        longest = max(width, height)
        if longest > 1600:
            ratio = 1600.0 / float(longest)
            image = image.resize((max(1, int(round(width * ratio))), max(1, int(round(height * ratio)))), Image.LANCZOS)
        has_alpha = image.mode in ("RGBA", "LA", "PA") or (image.mode == "P" and "transparency" in image.info)
        if has_alpha:
            rgba = image.convert("RGBA")
            background = Image.new("RGB", rgba.size, (255, 255, 255))
            background.paste(rgba, mask=rgba.split()[-1])
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=82, optimize=True, progressive=True)
        data = buffer.getvalue()
        if not data or len(data) >= size:
            try:
                upload.seek(0)
            except Exception:
                pass
            return upload
        new_name = os.path.splitext(name)[0] + ".jpg"
        return UploadedFile(ContentFile(data), name=new_name, content_type="image/jpeg", size=len(data))
    except Exception:
        try:
            upload.seek(0)
        except Exception:
            pass
        return upload


def validate_upload_chiffre(upload, kind):
    """Fichier chiffré de bout en bout : le contenu est illisible côté serveur.
    On contrôle seulement le type annoncé et la taille."""
    if kind not in MAX_SIZES:
        raise ValidationError("Type de fichier non autorisé.")
    content_type = (getattr(upload, "content_type", "") or "").lower().split(";")[0].strip()
    if kind == "image":
        if not (content_type.startswith("image/") or content_type == "application/octet-stream"):
            raise ValidationError("Format de photo non autorisé.")
    else:
        if content_type not in MIME_TYPES[kind]:
            raise ValidationError(f"Format de {MIME_LABELS[kind]} non autorisé.")
    if upload.size > MAX_SIZES[kind] + 4096:
        limit = MAX_SIZES[kind] // (1024 * 1024)
        raise ValidationError(f"Le fichier dépasse la limite de {limit} Mo.")
    return upload
