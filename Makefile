PY=python

.PHONY: install migrate seed run test check deploy backup reset

install:
	$(PY) -m pip install -r requirements.txt

migrate:
	$(PY) manage.py makemigrations accounts chat feed stories links notifications directory
	$(PY) manage.py migrate

seed:
	$(PY) manage.py seed_demo

run:
	$(PY) manage.py runserver

test:
	$(PY) manage.py test

check:
	$(PY) manage.py check

backup:
	$(PY) manage.py dumpdata --natural-foreign --natural-primary --indent 2 > backup.json

reset:
	rm -f db.sqlite3
	$(MAKE) migrate
	$(MAKE) seed

deploy:
	$(PY) manage.py collectstatic --noinput
	$(PY) manage.py check --deploy
