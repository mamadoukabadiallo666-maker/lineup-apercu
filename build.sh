#!/usr/bin/env bash
set -o errexit

pip install -r requirements-prod.txt
python manage.py makemigrations accounts chat feed stories links notifications directory --noinput
python manage.py migrate --noinput
python manage.py createcachetable || true
python manage.py createsuperuser --noinput || true
python manage.py collectstatic --noinput
python sync_schema.py || true
python manage.py secure_demo || true
if [ "${LINEUP_SEED_DEMO:-}" = "1" ]; then
    python manage.py seed_demo || true
fi
