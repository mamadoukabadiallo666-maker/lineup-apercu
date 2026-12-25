"""Stockage des médias : les nouveaux fichiers partent sur Supabase (S3),
les anciens fichiers encore présents dans Neon restent lisibles sans migration."""
from storages.backends.s3 import S3Storage

from config.db_storage import DatabaseStorage


class MediaStorage(S3Storage):
    @staticmethod
    def _dans_base(name):
        from accounts.models import StoredFile

        return StoredFile.objects.filter(name=name).exists()

    def exists(self, name):
        if self._dans_base(name):
            return True
        return super().exists(name)

    def open(self, name, mode="rb"):
        if self._dans_base(name):
            return DatabaseStorage()._open(name, mode)
        return super().open(name, mode)

    def size(self, name):
        if self._dans_base(name):
            return DatabaseStorage().size(name)
        return super().size(name)

    def delete(self, name):
        if self._dans_base(name):
            DatabaseStorage().delete(name)
        else:
            super().delete(name)

    def url(self, name):
        if self._dans_base(name):
            return DatabaseStorage().url(name)
        return super().url(name)
