import hashlib
import io
import mimetypes
import os
import tempfile
import threading

from django.conf import settings
from django.core.files.base import File
from django.core.files.storage import Storage
from django.http import Http404, HttpResponse, StreamingHttpResponse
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
        _media_cache_forget(name)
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
    response["Cache-Control"] = "private, max-age=604800"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    response["Content-Disposition"] = "inline"
    return response



# ---------------------------------------------------------------------------
# Cache local des photos, videos et sons : le serveur garde une copie des
# fichiers deja envoyes pour ne plus les redemander a Neon a chaque visite.
# Le cache est propre a l'instance Render et se vide tout seul au redemarrage.
# ---------------------------------------------------------------------------
_MEDIA_CACHE_DIR = os.path.join(tempfile.gettempdir(), "lineup-media-cache")
_MEDIA_CACHE_LIMIT = 220 * 1024 * 1024
_MEDIA_CACHE_MAX_ITEM = 32 * 1024 * 1024
_MEDIA_CACHE_LOCK = threading.Lock()


def _media_cache_path(name):
    key = hashlib.sha256(name.encode("utf-8", "ignore")).hexdigest()
    return os.path.join(_MEDIA_CACHE_DIR, key)


def _media_cache_read(name):
    try:
        p = _media_cache_path(name)
        if os.path.isfile(p):
            try:
                os.utime(p, None)
            except OSError:
                pass
            with open(p, "rb") as f:
                return f.read()
    except Exception:
        return None
    return None


def _media_cache_write(name, data):
    if len(data) > _MEDIA_CACHE_MAX_ITEM:
        return
    try:
        with _MEDIA_CACHE_LOCK:
            os.makedirs(_MEDIA_CACHE_DIR, exist_ok=True)
            p = _media_cache_path(name)
            tmp = p + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, p)
            items = []
            total = 0
            for entry in os.scandir(_MEDIA_CACHE_DIR):
                if entry.is_file():
                    st = entry.stat()
                    items.append((st.st_mtime, st.st_size, entry.path))
                    total += st.st_size
            if total > _MEDIA_CACHE_LIMIT:
                items.sort()
                for mt, size, fp in items:
                    try:
                        os.remove(fp)
                        total -= size
                    except OSError:
                        pass
                    if total <= _MEDIA_CACHE_LIMIT:
                        break
    except Exception:
        pass


def _media_cache_forget(name):
    try:
        os.remove(_media_cache_path(name))
    except OSError:
        pass


def _parse_range_header(range_header, total):
    """Retourne (debut, fin, statut) pour l'en-tete Range demande. Statut 416 si la plage est impossible."""
    start, end, status = 0, total - 1, 200
    if total and (range_header or "").startswith("bytes="):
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
                    return 0, total - 1, 416
                end = min(end, total - 1)
                status = 206
        except (ValueError, TypeError):
            start, end, status = 0, total - 1, 200
    return start, end, status


def _db_read_slice(path, start, length):
    """Lit dans la base uniquement le morceau demande (octets start a start+length-1)."""
    from django.db import connection

    from accounts.models import StoredFile

    if length <= 0:
        return b""
    if connection.vendor == "postgresql":
        quote = connection.ops.quote_name
        sql = (
            "SELECT substring(" + quote("content") + " from %s for %s) FROM "
            + quote(StoredFile._meta.db_table)
            + " WHERE " + quote("name") + " = %s"
        )
        with connection.cursor() as cursor:
            cursor.execute(sql, [start + 1, length, path])
            row = cursor.fetchone()
        if row is None:
            raise StoredFile.DoesNotExist(path)
        return bytes(row[0]) if row[0] is not None else b""
    record = StoredFile.objects.only("content").filter(name=path).first()
    if record is None:
        raise StoredFile.DoesNotExist(path)
    return bytes(record.content)[start:start + length]


def _db_slice_chunks(path, start, length, block=512 * 1024):
    """Envoie un gros fichier par blocs, sans jamais le charger entier en memoire."""
    position = start
    remaining = length
    while remaining > 0:
        size = min(block, remaining)
        try:
            part = _db_read_slice(path, position, size)
        except Exception:
            return
        if not part:
            return
        yield part
        position += len(part)
        remaining -= len(part)


def db_media(request, path):
    """Sert les fichiers stockes dans la base avec un type controle et les plages audio/video.

    Un gros fichier (au-dela de la taille du cache du serveur) n'est plus
    rapatrie entier a chaque morceau : seule la portion demandee est lue dans
    la base, puis envoyee par blocs.
    """
    from accounts.models import StoredFile

    ext, content_type = _safe_media_type(path)
    if content_type:
        cached = _media_cache_read(path)
        if cached is not None:
            return _media_response(request, cached, content_type)

    meta = StoredFile.objects.filter(name=path).values_list("size", "content_type").first()
    if meta is not None:
        total = int(meta[0] or 0)
        if not content_type:
            stored_type = (meta[1] or "").lower().split(";")[0].strip()
            if stored_type.startswith("image/"):
                content_type = stored_type
        final_type = content_type or "application/octet-stream"
        try:
            range_header = request.headers.get("Range", "")
        except Exception:
            range_header = request.META.get("HTTP_RANGE", "")
        start, end, status = _parse_range_header(range_header, total)
        if status == 416:
            return HttpResponse(status=416, headers={"Content-Range": "bytes */" + str(total), "Accept-Ranges": "bytes"})
        if total > _MEDIA_CACHE_MAX_ITEM:
            length = max(0, end - start + 1) if total else 0
            response = StreamingHttpResponse(
                _db_slice_chunks(path, start, length), status=status, content_type=final_type
            )
            response["Content-Length"] = str(length)
            response["Accept-Ranges"] = "bytes"
            if status == 206:
                response["Content-Range"] = "bytes " + str(start) + "-" + str(end) + "/" + str(total)
            response["Cache-Control"] = "private, max-age=604800"
            response["X-Content-Type-Options"] = "nosniff"
            response["Content-Security-Policy"] = "default-src 'none'; sandbox"
            response["Content-Disposition"] = "inline"
            return response
        record = StoredFile.objects.only("content").filter(name=path).first()
        if record is not None:
            data = bytes(record.content)
            if content_type:
                _media_cache_write(path, data)
            return _media_response(request, data, final_type)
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
