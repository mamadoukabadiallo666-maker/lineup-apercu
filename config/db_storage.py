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


def db_media(request, path):
    """Sert les fichiers stockes dans la base ; retombe sur le disque si besoin."""
    from accounts.models import StoredFile

    record = StoredFile.objects.filter(name=path).first()
    if record is not None:
        data = bytes(record.content)
        content_type = (
            record.content_type
            or mimetypes.guess_type(path)[0]
            or "application/octet-stream"
        )
        response = HttpResponse(data, content_type=content_type)
        response["Content-Length"] = str(len(data))
        response["Cache-Control"] = "public, max-age=31536000, immutable"
        return response
    from django.views.static import serve as static_serve

    try:
        return static_serve(request, path, document_root=settings.MEDIA_ROOT)
    except Http404:
        raise Http404("Fichier introuvable.")
