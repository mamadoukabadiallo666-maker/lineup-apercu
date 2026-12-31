# LineUp — réseau social sous forme de messagerie

Application Django 5 qui reprend la forme de WhatsApp (discussions, groupes,
statuts de 24 h, pièces jointes) et les fonctions de Facebook (publications,
réactions, commentaires, partages, pages, événements, marketplace), avec des
liens courts pour chaque objet.

## Ce qui est implémenté

| Domaine | Détail |
|---|---|
| Comptes | Inscription, connexion, profil (photo, couverture, bio, ville), abonnements et amis |
| Messagerie | Discussions privées, groupes, pièces jointes, réponses citées, réactions, épinglage, ajout de membres, actualisation automatique (sondage toutes les 4 s) |
| Fil | Publications texte et image, audience (public, amis, privé), 6 réactions, commentaires et réponses, enregistrements, partage en message ou sur le profil |
| Statuts | Texte, photo ou vidéo, expiration 24 h, spectateurs, réponse en privé |
| Liens | Modèle de lien court `/l/<code>/`, redirection vers le profil, la publication, le groupe, la page, l'événement ou l'annonce |
| Pages | Création, abonnement, publications, coordonnées |
| Événements | Création, participation, intéressé, compteurs |
| Marketplace | Annonces avec photo, prix, catégorie, contact vendeur, marquage vendu |
| Notifications | Réactions, commentaires, abonnements, messages, partages, événements, compteur dans la barre |
| Recherche | Personnes, publications, groupes, pages, événements |
| Administration | Toutes les entités sont enregistrées dans `/admin/` |

## Installation

```bash
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# renseignez DJANGO_SECRET_KEY dans .env

python manage.py makemigrations accounts chat feed stories links notifications directory
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo        # jeu de données de démonstration
python manage.py runserver
```

Ouvrez http://127.0.0.1:8000

Comptes de démonstration : `amina`, `moussa`, `fatou` — mot de passe `lineup2026`.

## Routes principales

| URL | Rôle |
|---|---|
| `/discussions/` | Liste des discussions (écran d'accueil) |
| `/discussions/<id>/` | Conversation |
| `/` | Fil d'actualité |
| `/explorer/` | Publications publiques |
| `/statuts/` | Statuts actifs |
| `/p/<id>/` | Publication et commentaires |
| `/u/<pseudo>/` | Profil |
| `/pages/`, `/evenements/`, `/marketplace/` | Annuaire |
| `/recherche/?q=` | Recherche unifiée |
| `/l/<code>/` | Lien court |
| `/admin/` | Administration |

## Structure

```
lineup/
├── config/         réglages, URLs, WSGI
├── accounts/       comptes, profils, abonnements
├── chat/           discussions, groupes, messages
├── feed/           publications, réactions, commentaires, partages
├── stories/        statuts 24 h
├── links/          liens courts et redirections
├── notifications/  notifications et compteurs
├── directory/      pages, événements, marketplace
├── templates/      gabarits HTML
└── static/css/     feuille de style
```

## Choix techniques

- **Django 5, SQLite en développement** ; passer à PostgreSQL en production.
- **Temps réel par sondage HTTP** (toutes les 4 secondes) pour rester simple à déployer. Pour passer à WebSocket : Django Channels + Redis.
- **Médias sur disque** (`media/`), à remplacer par un stockage objet (S3) en production.
- **Authentification Django standard**, profil créé automatiquement par signal.

## Limites connues

- Appels audio et vidéo non inclus (nécessitent WebRTC et un serveur TURN).
- Chiffrement de bout en bout non inclus : à traiter en V2.
- Pas de notifications push mobiles (Firebase/APNs).
- Les directs, canaux et publicité ne sont pas implémentés.

## Tests

```bash
python manage.py test
```

Les tests couvrent la création de profil, la visibilité des publications, les
réactions, les liens courts, les abonnements, l'envoi de messages et les
permissions des discussions.

## Production

1. `DJANGO_DEBUG=0`, clé secrète longue et aléatoire, `DJANGO_ALLOWED_HOSTS` renseigné.
2. PostgreSQL + Gunicorn + Nginx.
3. `python manage.py collectstatic`.
4. `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE` à `True`.


