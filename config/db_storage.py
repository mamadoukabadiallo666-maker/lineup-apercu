import io
import mimetypes

from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import Storage
from django.http import Http404, HttpResponse
from django.utils.deconstruct import deconstructible


@deconstructible
class DatabaseStorage(Storage):
    """Stockage des fichiers dans la base Neon : ils survivent aux redemarrages."""

    def _save(self, name, content):
        from accounts.models import StoredFile

        try:
            content.seek(0)
        except Exception:
            pass
        data = content.read()
        if isinstance(data, str):
            data = data.encode("utf-8")
        content_type = getattr(content, "content_type", "") or ""
        if not content_type:
            content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        StoredFile.objects.update_or_create(
            name=name,
            defaults={"content": data, "size": len(data), "content_type": content_type},
        )
        return name

    def _open(self, name, mode="rb"):
        from accounts.models import StoredFile

        record = StoredFile.objects.filter(name=name).first()
        if record is None:
            raise FileNotFoundError(name)
        return File(io.BytesIO(bytes(record.content)), name=name)

    def exists(self, name):
        from accounts.models import StoredFile

        return StoredFile.objects.filter(name=name).exists()

    def delete(self, name):
        from accounts.models import StoredFile

        StoredFile.objects.filter(name=name).delete()

    def size(self, name):
        from accounts.models import StoredFile

        record = StoredFile.objects.filter(name=name).only("size").first()
        return record.size if record else 0

    def url(self, name):
        from django.urls import reverse

        return reverse("db_media", kwargs={"path": name})


from config.uploads import IMAGE_EXTENSIONS

SAFE_MEDIA_TYPES = {("." + ext): mime for ext, mime in IMAGE_EXTENSIONS.items()}
SAFE_MEDIA_TYPES.update({
    ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
    ".3gp": "video/3gpp",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".ogg": "audio/ogg",
    ".wav": "audio/wav", ".aac": "audio/aac",
})


def _safe_media_type(path):
    import os

    ext = os.path.splitext(path or "")[1].lower()
    return ext, SAFE_MEDIA_TYPES.get(ext)


def db_media(request, path):
    """Sert les fichiers stockes dans la base avec un type controle."""
    from accounts.models import StoredFile

    ext, content_type = _safe_media_type(path)
    record = StoredFile.objects.filter(name=path).first()
    if record is not None:
        if not content_type:
            stored_type = (record.content_type or "").lower().split(";")[0].strip()
            if stored_type.startswith("image/"):
                content_type = stored_type
        data = bytes(record.content)
        response = HttpResponse(
            data,
            content_type=content_type or "application/octet-stream",
        )
        response["Content-Length"] = str(len(data))
        response["Cache-Control"] = "private, max-age=86400"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "default-src 'none'; sandbox"
        response["Content-Disposition"] = "inline" if content_type else "attachment"
        return response
    from django.views.static import serve as static_serve

    if not content_type:
        raise Http404("Fichier introuvable.")
    try:
        resp = static_serve(request, path, document_root=settings.MEDIA_ROOT)
        resp["Content-Type"] = content_type
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return resp
    except Http404:
        raise Http404("Fichier introuvable.")
