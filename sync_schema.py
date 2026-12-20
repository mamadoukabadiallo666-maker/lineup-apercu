"""Synchronise la base Neon avec les modeles Django (tables et colonnes manquantes).

Execute au deploiement car les migrations generees automatiquement ne sont pas
conservees dans le depot. Ajoute uniquement ce qui manque, sans supprimer de donnees.
"""
import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.apps import apps  # noqa: E402
from django.db import connection  # noqa: E402

EXCLUDED_APPS = {"contenttypes", "auth", "admin", "sessions"}


def table_names():
    with connection.cursor() as cursor:
        return set(connection.introspection.table_names(cursor))


def columns_of(table):
    with connection.cursor() as cursor:
        return {col.name for col in connection.introspection.get_table_description(cursor, table)}


def sync_model(model):
    table = model._meta.db_table
    tables = table_names()
    if table not in tables:
        print(f"SYNC create table {table}", flush=True)
        with connection.schema_editor() as editor:
            editor.create_model(model)
        return True

    changed = False
    existing = columns_of(table)
    for field in model._meta.local_fields:
        if field.column not in existing:
            print(f"SYNC add column {table}.{field.column}", flush=True)
            with connection.schema_editor() as editor:
                editor.add_field(model, field)
            changed = True

    for m2m in model._meta.local_many_to_many:
        through = m2m.remote_field.through
        through_table = through._meta.db_table
        if through_table not in table_names():
            print(f"SYNC create m2m table {through_table}", flush=True)
            with connection.schema_editor() as editor:
                editor.create_model(through)
            changed = True
    return changed


models = [
    model
    for model in apps.get_models()
    if model._meta.app_label not in EXCLUDED_APPS and not model._meta.auto_created
]

for attempt in range(3):
    remaining = []
    for model in models:
        try:
            sync_model(model)
        except Exception as exc:
            print(f"SYNC retry {model._meta.db_table}: {exc}", flush=True)
            remaining.append(model)
    if not remaining:
        break
    models = remaining

print("SYNC termine", flush=True)
