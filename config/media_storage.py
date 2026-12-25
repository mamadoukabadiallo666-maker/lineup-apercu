"""Stockage des médias de LineUp.

Les nouveaux fichiers partent sur Supabase Storage (compatible S3) dès que
l'administrateur a collé ses deux clés dans LineUp. Les anciens fichiers
encore présents dans Neon restent lisibles sans migration.
"""
import os

from django.conf import settings
from django.core.files.storage import Storage

from config.db_storage import DatabaseStorage


def _from_env():
    bucket = os.environ.get("S3_BUCKET_NAME", "").strip()
    if not bucket:
        return None
    access = os.environ.get("S3_ACCESS_KEY_ID", "").strip()
    secret = os.environ.get("S3_SECRET_ACCESS_KEY", "").strip()
    if not access or not secret:
        return None
    return {
        "bucket_name": bucket,
        "endpoint_url": os.environ.get("S3_ENDPOINT_URL", "").strip(),
        "region_name": os.environ.get("S3_REGION", "eu-central-1").strip() or "eu-central-1",
        "access_key": access,
        "secret_key": secret,
        "custom_domain": os.environ.get("S3_PUBLIC_DOMAIN", "").strip() or None,
    }


def _project_url(endpoint):
    """https://ref.storage.supabase.co/storage/v1/s3 -> https://ref.supabase.co"""
    hote = endpoint.split("//")[-1].split("/")[0]
    ref = hote.split(".")[0]
    return "https://" + ref + ".supabase.co"


def db_config_from_model(conf):
    from config.mail_backend import decrypt_password

    if not conf:
        return None
    secret = decrypt_password(conf.secret_enc)
    if not (conf.bucket and conf.endpoint and secret):
        return None
    cle = (conf.access_key_id or "").strip()
    endpoint = conf.endpoint.strip().replace("ssnojgigqnegttxwifykm", "ssnojgiqnegttxwifykm").replace("ssnojgignegttxwifykm", "ssnojgiqnegttxwifykm")
    domaine = (conf.public_domain or "").strip().replace("ssnojgigqnegttxwifykm", "ssnojgiqnegttxwifykm").replace("ssnojgignegttxwifykm", "ssnojgiqnegttxwifykm") or None
    if cle == "service-role":
        return {
            "mode": "rest",
            "bucket_name": conf.bucket.strip(),
            "project_url": _project_url(endpoint),
            "service_key": secret,
            "custom_domain": domaine,
        }
    if not cle:
        return None
    return {
        "mode": "s3",
        "bucket_name": conf.bucket.strip(),
        "endpoint_url": endpoint,
        "region_name": (conf.region or "eu-central-1").strip(),
        "access_key": cle,
        "secret_key": secret,
        "custom_domain": domaine,
    }


def _from_db():
    try:
        from accounts.models import MediaSettings

        conf = MediaSettings.objects.order_by("-pk").first()
    except Exception:
        return None
    return db_config_from_model(conf)


def current_config():
    conf = _from_db()
    if conf:
        return conf
    return _from_env()


class SupabaseRestStorage(Storage):
    """Envoi via l'API Storage officielle de Supabase (clé service_role)."""

    def __init__(self, conf):
        self.bucket_name = conf["bucket_name"]
        self.project_url = conf["project_url"].rstrip("/")
        self.service_key = conf["service_key"]
        self.custom_domain = conf.get("custom_domain")

    def _headers(self, extra=None):
        h = {"apikey": self.service_key}
        if not self.service_key.startswith("sb_secret_"):
            h["Authorization"] = "Bearer " + self.service_key
        if extra:
            h.update(extra)
        return h

    def put_bytes(self, name, data, content_type=None):
        import json as _json
        import mimetypes
        from urllib.parse import quote
        from urllib.request import Request, urlopen

        if isinstance(data, str):
            data = data.encode("utf-8")
        ctype = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
        url = self.project_url + "/storage/v1/object/" + self.bucket_name + "/" + quote(name, safe="/")
        req = Request(
            url,
            data=data,
            method="POST",
            headers=self._headers({"Content-Type": ctype, "x-upsert": "true", "Cache-Control": "3600"}),
        )
        try:
            with urlopen(req, timeout=40) as rep:
                rep.read()
        except Exception as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:240]
            except Exception:
                detail = str(exc)[:240]
            raise RuntimeError("Supabase a refusé le fichier : " + detail)

    def _save(self, name, content):
        try:
            content.seek(0)
        except Exception:
            pass
        data = content.read()
        ctype = getattr(content, "content_type", "") or None
        self.put_bytes(name, data, ctype)
        return name

    def url(self, name):
        from urllib.parse import quote
        return self.project_url + "/storage/v1/object/public/" + self.bucket_name + "/" + quote(name, safe="/")

    def exists(self, name):
        from urllib.error import HTTPError, URLError
        from urllib.request import Request, urlopen
        try:
            req = Request(self.url(name), method="HEAD")
            with urlopen(req, timeout=20) as rep:
                return 200 <= rep.status < 300
        except HTTPError as exc:
            if exc.code in (401, 403, 404):
                return False
            raise
        except URLError:
            return False

    def size(self, name):
        from urllib.request import Request, urlopen
        req = Request(self.url(name), method="HEAD")
        with urlopen(req, timeout=20) as rep:
            return int(rep.headers.get("Content-Length") or 0)

    def _open(self, name, mode="rb"):
        from urllib.request import urlopen
        return urlopen(self.url(name), timeout=30)

    def delete(self, name):
        import json as _json
        from urllib.request import Request, urlopen
        url = self.project_url + "/storage/v1/object/" + self.bucket_name
        body = _json.dumps({"prefixes": [name]}).encode("utf-8")
        req = Request(url, data=body, method="DELETE", headers=self._headers({"Content-Type": "application/json"}))
        with urlopen(req, timeout=30) as rep:
            rep.read()


def build_storage(conf):
    if conf.get("mode") == "rest":
        return SupabaseRestStorage(conf)
    return build_s3_storage(conf)


def build_s3_storage(conf):
    from botocore.config import Config
    from storages.backends.s3 import S3Storage

    client_config = Config(
        signature_version="s3v4",
        s3={"addressing_style": "path"},
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
    )
    options = {
        "bucket_name": conf["bucket_name"],
        "region_name": conf.get("region_name") or "eu-central-1",
        "endpoint_url": conf.get("endpoint_url") or None,
        "access_key": conf.get("access_key") or None,
        "secret_key": conf.get("secret_key") or None,
        "addressing_style": "path",
        "querystring_auth": False,
        "file_overwrite": False,
        "default_acl": None,
        "client_config": client_config,
    }
    if conf.get("custom_domain"):
        options["custom_domain"] = conf["custom_domain"]
    return S3Storage(**options)


def upload_bytes(storage, name, data, content_type=None):
    """Envoie un fichier avec une taille connue (évite le 400 Bad Request de Supabase)."""
    import mimetypes

    if isinstance(data, str):
        data = data.encode("utf-8")
    ctype = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"
    if hasattr(storage, "put_bytes"):
        storage.put_bytes(name, data, ctype)
        return
    client = storage.connection.meta.client
    client.put_object(
        Bucket=storage.bucket_name,
        Key=name,
        Body=data,
        ContentType=ctype,
        ContentLength=len(data),
    )


class MediaStorage(Storage):
    """Nouveaux médias sur Supabase ; anciens médias encore dans Neon lisibles."""

    def __init__(self):
        self._legacy = DatabaseStorage()
        self._s3 = None
        self._sig = None

    def _backend(self):
        conf = current_config()
        if not conf:
            self._s3 = None
            self._sig = None
            return None
        sig = repr(sorted(conf.items()))
        if sig != self._sig:
            try:
                self._s3 = build_storage(conf)
            except Exception:
                self._s3 = None
            self._sig = sig
        return self._s3

    @staticmethod
    def _dans_base(name):
        from accounts.models import StoredFile

        return StoredFile.objects.filter(name=name).exists()

    def _save(self, name, content):
        s3 = self._backend()
        if s3 is None:
            return self._legacy._save(name, content)
        try:
            content.seek(0)
        except Exception:
            pass
        data = content.read()
        if isinstance(data, str):
            data = data.encode("utf-8")
        ctype = getattr(content, "content_type", "") or None
        upload_bytes(s3, name, data, ctype)
        return name

    def exists(self, name):
        if self._dans_base(name):
            return True
        s3 = self._backend()
        if s3 is not None:
            try:
                return s3.exists(name)
            except Exception:
                return False
        return self._legacy.exists(name)

    def open(self, name, mode="rb"):
        if self._dans_base(name):
            return self._legacy._open(name, mode)
        s3 = self._backend()
        if s3 is not None:
            return s3.open(name, mode)
        return self._legacy._open(name, mode)

    def size(self, name):
        if self._dans_base(name):
            return self._legacy.size(name)
        s3 = self._backend()
        if s3 is not None:
            return s3.size(name)
        return self._legacy.size(name)

    def delete(self, name):
        if self._dans_base(name):
            self._legacy.delete(name)
            return
        s3 = self._backend()
        if s3 is not None:
            s3.delete(name)
        else:
            self._legacy.delete(name)

    def url(self, name):
        if self._dans_base(name):
            return self._legacy.url(name)
        s3 = self._backend()
        if s3 is not None:
            return s3.url(name)
        return self._legacy.url(name)
