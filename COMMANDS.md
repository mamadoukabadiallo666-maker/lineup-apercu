---
title: "LineUp — toutes les commandes"
subtitle: "Installation, développement, données, tests et déploiement"
date: "22 novembre 2026"
---

# 1. Prérequis

- Python 3.11 ou plus récent (`python --version`)
- pip et venv
- Git (facultatif)
- Docker (facultatif, pour le déploiement)

# 2. Installation locale

## 2.1 Créer et activer l'environnement

```bash
# Linux / macOS
python3 -m venv venv
source venv/bin/activate

# Windows (PowerShell)
python -m venv venv
venv\Scripts\Activate.ps1
```

## 2.2 Installer les dépendances

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

Pour la production (Gunicorn + PostgreSQL) :

```bash
pip install -r requirements-prod.txt
```

## 2.3 Configurer l'environnement

```bash
cp .env.example .env
```

Contenu type de `.env` :

```bash
DJANGO_SECRET_KEY=une-cle-longue-et-aleatoire
DJANGO_DEBUG=1
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
```

Générer une clé secrète :

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

# 3. Base de données et premiers pas

```bash
# Créer les fichiers de migration
python manage.py makemigrations accounts chat feed stories links notifications directory

# Appliquer les migrations
python manage.py migrate

# Créer un administrateur (suivre les questions)
python manage.py createsuperuser

# Charger le jeu de démonstration (amina, moussa, fatou / lineup2026)
python manage.py seed_demo

# Lancer le serveur de développement
python manage.py runserver

# Sur le réseau local (téléphone sur le même Wi-Fi)
python manage.py runserver 0.0.0.0:8000
```

Adresses : application `http://127.0.0.1:8000`, administration `http://127.0.0.1:8000/admin/`.

# 4. Commandes utiles au quotidien

```bash
python manage.py check                # vérifier la configuration
python manage.py check --deploy       # vérifier avant mise en production
python manage.py test                 # tous les tests
python manage.py test feed            # tests d'une application
python manage.py test feed.tests.FeedTests.test_reaction_toggle
python manage.py shell                # console Python avec Django chargé
python manage.py showmigrations       # état des migrations
python manage.py sqlmigrate feed 0001 # SQL d'une migration
python manage.py changepassword amina # changer un mot de passe
```

# 5. Données : sauvegarde, restauration, réinitialisation

```bash
# Sauvegarde complète au format JSON
python manage.py dumpdata --natural-foreign --natural-primary --indent 2 > backup.json

# Sauvegarde d'une seule application
python manage.py dumpdata feed --indent 2 > feed.json

# Restauration
python manage.py loaddata backup.json

# Vider la base (conserve le schéma)
python manage.py flush

# Repartir de zéro
rm -f db.sqlite3
python manage.py migrate
python manage.py seed_demo
```

Sauvegarde SQLite par simple copie :

```bash
cp db.sqlite3 db-$(date +%F).sqlite3
```

Sauvegarde PostgreSQL :

```bash
pg_dump -U lineup -h localhost lineup > lineup-$(date +%F).sql
psql -U lineup -h localhost lineup < lineup-2026-11-22.sql
```

# 6. Fichiers statiques et médias

```bash
python manage.py collectstatic --noinput
python manage.py findstatic css/style.css
```

Les médias envoyés par les utilisateurs sont stockés dans `media/` en développement. En production, utiliser un stockage objet (S3, Cloudflare R2) et servir `media/` par le CDN.

# 7. Développement avec Docker

```bash
# Construire et lancer l'application + PostgreSQL
docker compose up --build

# En arrière-plan
docker compose up -d --build

# Appliquer les migrations dans le conteneur
docker compose exec web python manage.py migrate

# Créer un administrateur
docker compose exec web python manage.py createsuperuser

# Charger la démonstration
docker compose exec web python manage.py seed_demo

# Voir les journaux
docker compose logs -f web

# Arrêter
docker compose down

# Arrêter et supprimer les volumes (perte des données)
docker compose down -v

# Ouvrir un shell dans le conteneur
docker compose exec web sh
docker compose exec db psql -U lineup -d lineup
```

# 8. Déploiement manuel (Gunicorn + Nginx)

```bash
# 1. Dépendances de production
pip install -r requirements-prod.txt

# 2. Variables d'environnement
export DJANGO_DEBUG=0
export DJANGO_SECRET_KEY="votre-cle"
export DJANGO_ALLOWED_HOSTS="lineup.example.com"

# 3. Base et fichiers statiques
python manage.py migrate
python manage.py collectstatic --noinput

# 4. Lancer Gunicorn
gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3
```

Exemple de service systemd (`/etc/systemd/system/lineup.service`) :

```ini
[Unit]
Description=LineUp
After=network.target

[Service]
User=www-data
WorkingDirectory=/var/www/lineup
EnvironmentFile=/var/www/lineup/.env
ExecStart=/var/www/lineup/venv/bin/gunicorn config.wsgi:application --bind unix:/run/lineup.sock --workers 3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now lineup
sudo systemctl status lineup
sudo journalctl -u lineup -f
```

Exemple de Nginx (`/etc/nginx/sites-available/lineup`) :

```nginx
server {
    listen 80;
    server_name lineup.example.com;

    location /static/ { alias /var/www/lineup/staticfiles/; }
    location /media/  { alias /var/www/lineup/media/; }

    location / {
        proxy_pass http://unix:/run/lineup.sock;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/lineup /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
sudo certbot --nginx -d lineup.example.com
```

# 9. PostgreSQL

```bash
sudo -u postgres psql

CREATE DATABASE lineup;
CREATE USER lineup WITH PASSWORD 'motdepasse';
GRANT ALL PRIVILEGES ON DATABASE lineup TO lineup;
\q
```

Variables à renseigner :

```bash
POSTGRES_DB=lineup
POSTGRES_USER=lineup
POSTGRES_PASSWORD=motdepasse
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
```

# 10. Raccourcis Makefile

```bash
make install     # dépendances
make migrate     # migrations et application
make seed        # données de démonstration
make run         # serveur de développement
make test        # tests
make check       # vérification Django
make backup      # export JSON
make reset       # base neuve + démonstration
make deploy      # collectstatic + check --deploy
```

# 11. Git

```bash
git init
git add .
git commit -m "LineUp : première version"
git branch -M main
git remote add origin https://github.com/votre-compte/lineup.git
git push -u origin main
```

# 12. Dépannage

| Problème | Commande ou solution |
|---|---|
| Port 8000 occupé | `python manage.py runserver 8001` |
| Table manquante | `python manage.py migrate` |
| Modèle modifié sans migration | `python manage.py makemigrations` puis `migrate` |
| Erreur de permissions sur `media/` | `chmod -R u+rwX media` |
| Statique absent en production | `python manage.py collectstatic` |
| Mot de passe oublié | `python manage.py changepassword pseudo` |
| Base corrompue en développement | `rm db.sqlite3` puis `migrate` et `seed_demo` |
| Voir les requêtes SQL | ajouter `--verbosity 2` ou Django Debug Toolbar |

# 13. Liste des commandes du projet

```bash
python manage.py help
python manage.py seed_demo
```

Commandes personnalisées disponibles : `seed_demo`.

# 14. Vérifications avant livraison

```bash
python manage.py check --deploy
python manage.py test
python manage.py makemigrations --check --dry-run
python manage.py collectstatic --noinput --dry-run
```
