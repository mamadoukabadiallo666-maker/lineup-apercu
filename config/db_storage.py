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


def _media_response(request, data, content_type):
    total = len(data)
    start = 0
    end = total - 1
    status = 200
    range_header = ""
    try:
        range_header = request.headers.get("Range", "")
    except Exception:
        range_header = request.META.get("HTTP_RANGE", "")
    if total and range_header.startswith("bytes="):
        spec = range_header.split("=", 1)[1].split(",", 1)[0].strip()
        try:
            if "-" in spec:
                first, last = spec.split("-", 1)
                if first == "":
                    suffix = int(last)
                    if suffix <= 0:
                        raise ValueError
                    start = max(0, total - suffix)
                else:
                    start = int(first)
                    end = int(last) if last else total - 1
                if start < 0 or start >= total or end < start:
                    return HttpResponse(status=416, headers={"Content-Range": f"bytes */{total}", "Accept-Ranges": "bytes"})
                end = min(end, total - 1)
                status = 206
        except (ValueError, TypeError):
            start, end, status = 0, total - 1, 200
    payload = data[start:end + 1] if total else b""
    response = HttpResponse(payload, status=status, content_type=content_type)
    response["Content-Length"] = str(len(payload))
    response["Accept-Ranges"] = "bytes"
    if status == 206:
        response["Content-Range"] = f"bytes {start}-{end}/{total}"
    response["Cache-Control"] = "private, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Content-Disposition"] = "inline"
    return response


def db_media(request, path):
    """Sert les fichiers stockés dans la base avec un type contrôlé et les plages audio/vidéo."""
    from accounts.models import StoredFile

    ext, content_type = _safe_media_type(path)
    record = StoredFile.objects.filter(name=path).first()
    if record is not None:
        if not content_type:
            stored_type = (record.content_type or "").lower().split(";")[0].strip()
            if stored_type.startswith("image/"):
                content_type = stored_type
        data = bytes(record.content)
        return _media_response(request, data, content_type or "application/octet-stream")
    from django.views.static import serve as static_serve

    if not content_type:
        raise Http404("Fichier introuvable.")
    try:
        resp = static_serve(request, path, document_root=settings.MEDIA_ROOT)
        resp["Content-Type"] = content_type
        resp["Accept-Ranges"] = "bytes"
        resp["X-Content-Type-Options"] = "nosniff"
        resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
        return resp
    except Http404:
        raise Http404("Fichier introuvable.")
