# LineUp — Guide du développeur

> Prise en main rapide pour toute personne qui reprend le code de LineUp.
> Ce guide est mis à jour à chaque changement, comme `CLAUDE.md` et `docs/PASSATION.md`.

## 1. En une minute

- **LineUp** : réseau social guinéen / ouest-africain — messagerie façon WhatsApp, fil et fonctionnalités façon Facebook, léger pour les données mobiles.
- **Technologie** : Python 3 et **Django 5**, base **PostgreSQL** (Neon), fichiers (photos, vidéos, notes vocales) sur **Supabase Storage**, hébergement **Render**.
- **Dépôt** : GitHub privé `mamadoukabadiallo666-maker/lineup-apercu`, branche **main** = source de vérité.
- **Mise en ligne** : chaque envoi sur `main` (push) déclenche automatiquement un redéploiement Render (~1 à 2 min). Adresse : https://lineup-66lo.onrender.com — état : `/sante/`.
- **Langue du code** : les noms de fonctions, modèles, champs et textes sont en français. C'est une convention du projet : la respecter.
- **Admin** : un seul compte administrateur (staff), protégé par code à deux facteurs. Les pages d'administration font `_staff_only(request)` (404 sinon).

## 2. Organigramme du dépôt

```
lineup-apercu/
├── manage.py                  point d'entrée Django
├── build.sh                   script de build Render (voir §7)
├── render.yaml, gunicorn.conf.py, Dockerfile, docker-compose.yml
├── requirements.txt, requirements-prod.txt
├── sync_schema.py             alignement/confort de schéma au démarrage
├── config/                    socle : réglages, urls, middleware, stockage
├── accounts/                  comptes, amis, profils, administration, sécurité
├── chat/                      discussions, groupes, messages, appels
├── feed/                      fil, publications, réactions, reels, directs, sondages, Programme Créateurs
├── stories/                   statuts 24 h
├── links/                     liens courts (/l/<code>)
├── notifications/             notifications dans l'app + push Android
├── directory/                 pages, événements, marketplace (annonces)
├── templates/                 87 gabarits HTML (voir §5)
├── static/                    CSS, JavaScript, images
├── docs/                      PASSATION.md, GUIDE_DEVELOPPEUR.md, index.html
└── .github/workflows/         sauvegarde nocturne automatique (backup.yml)
```

### config/ — le socle

| Fichier | Rôle |
|---|---|
| `settings.py` | réglages : apps installées, middleware, base via `DATABASE_URL`, cache en base (« lineup_cache »), langue fr, fuseau Africa/Conakry, stockage |
| `urls.py` | racine : /admin/, /sante/, /confidentialite/, puis les urls de chaque app + /media/ |
| `middleware.py` | IntrusionShield, Monitor, Maintenance, AccountGate, InterfaceLanguage, Presence, AdminLoginThrottle, SecurityHeaders |
| `db_storage.py` | `DatabaseStorage` : stockage des fichiers dans la base (secours quand Supabase n'est pas configuré) |
| `media_storage.py` | `MediaStorage` : envoi des fichiers vers **Supabase** (compatible S3) |
| `views.py` | `/sante/` et la page de confidentialité |
| `geo.py` | pays / ville estimés à partir de la requête |
| `mail_backend.py` | envoi d'e-mails (Brevo) |
| `uploads.py` | contrôle des envois (taille, type) |

### accounts/ — les gens

Modèles : `Profile`, `Follow`, `Friendship`, `Block`, `Report`, `StoredFile`, `DailyActivity`, `MailSettings`, `BackupRecord`, `SecurityEvent`, `BlockedIP`, `MonitorEvent`, `MonitorSetting`, `ServiceSample`, `MediaSettings`.

- `views.py` : inscription, connexion (avec limitation des essais), 2FA, profils, amis, assistant, statistiques, globe, e-mails, stockage, sécurité, surveillance, « Mes statistiques » (`profile_dashboard` + `profile_dashboard_section`), `_staff_only`.
- `monitoring.py` : journal d'événements + `setting_get` / `setting_set` (les réglages de l'admin y sont rangés).
- `twofa.py` + `middleware.py` : code à deux facteurs de l'administrateur.
- `security.py`, `backup.py`, `assistant.py`, `i18n.py`, `context_processors.py`.
- `management/commands/` : `migrer_medias` (ancienne base → Supabase), `reset_2fa`.
- `templatetags/lineup_admin.py`, `lineup_i18n.py`.

### chat/ — les discussions

Modèles : `Conversation` (privée ou groupe), `Participant`, `Message`, `MessageReaction`, `Call` (appel 1 à 1), `GroupCall`, `GroupCallInvite`, `GroupCallMember`, `GroupCallSignal`.

Vues : boîte de réception, discussion (écriture, pièces jointes, réponses, épinglage), groupes (rôles, paramètres, lien d'invitation), appels audio/vidéo 1 à 1 et **appels de groupe**. Les appels de groupe utilisent un moteur WebRTC en maillage écrit pour LineUp (`static/js/group_calls.js`, `group_ring.js`) : le son et l'image passent directement entre téléphones ; **ne pas réintroduire Jitsi**.

### feed/ — le fil et les créateurs

Modèles : `Post`, `Reaction`, `Comment`, `Share`, `SavedPost`, `Reel`, `ReelLike`, `ReelComment`, `ReelSave`, `ReelShare`, `LiveStream`, `LiveClip`, `LiveViewer`, `LiveComment`, `HiddenPost`, `MutedAuthor`, `PostImage`, `Poll`, `PollOption`, `PollVote`, `PostView`.

- `views.py` : fil (avec actualisation et suite), explorer, recherche, création de publication, détail, réactions, commentaires, partages, reels, directs, souvenirs, enregistrements, pages publiques `createurs` et `admin_createurs`.
- `createurs.py` : **Programme Créateurs** — `classement()` (classement mensuel : 1 point par vue, 3 par commentaire reçu, 1 par réaction reçue, publications publiques du mois seulement), `lire_reglages` / `enregistrer_reglages`, `ma_situation(user)` (place, points, retard sur le podium pour « Mes statistiques »), `ensure_postview_table()`.
- `services.py` : aide au fil ; `management/commands/` : `seed_demo`, `secure_demo` (désactive les comptes de démonstration).

### stories/ — les statuts 24 h

`Story`, `StoryView`, `StoryReaction` ; vues liste, création, visionneuse, spectateurs, et barre de statuts dans le fil.

### links/, notifications/, directory/

- `links` : `ShortLink` — liens courts `/l/<code>`.
- `notifications` : `Notification`, `DeviceToken`, `PushSettings` ; `services.notify(...)` crée la notification et l'envoi push (`push.py`) ; `views.py` liste des notifications.
- `directory` : `Page`, `PageFollow`, `Event`, `EventAttendee`, `Listing` — pages, événements et marketplace (annonces).

### templates/ — les gabarits

- `base.html` : entête fixe, barre du bas, tiroir latéral, et **tous les symboles d'icônes SVG** (`#i-heart`, `#i-eye`, …). On les utilise avec `<svg class="icon"><use href="#i-eye"></use></svg>`.
- `accounts/_insights_css.html` + `accounts/_insights_icons.html` : le design « **LineUp Insights** » (sombre, cartes, tuiles) utilisé par l'administration, le tableau de bord « Mes statistiques » et ses pages de détail.
- Un dossier par application : `accounts/`, `chat/`, `feed/`, `stories/`, `links/`, `notifications/`, `directory/`, `legal/privacy.html`, `admin/` (personnalisation de l'admin Django).

### static/ — le navigateur

CSS : `css/style.css`, `css/feed_fb.css`. JavaScript : `admin_globe.js` (globe 3D), `calls.js` (appels 1 à 1), `group_calls.js` et `group_ring.js` (appels de groupe), `feed.js`, `feed_live.js`, `feed_poll.js`, `geoloc.js`, `notifsound.js`, `stories.js`, `uploads.js`. `lu-surveillance.txt` = marqueur public de version.

## 3. Parcours d'une requête

1. Le téléphone appelle https://lineup-66lo.onrender.com/… ; Render exécute **Gunicorn** (`config.wsgi:application`, 2 processus, délai 60 s).
2. Les **middlewares** (`config.middleware`, dans l'ordre de `settings.MIDDLEWARE`) :
   - `IntrusionShieldMiddleware` : blocages et événements de sécurité ;
   - `MonitorMiddleware` : journal et mesure ;
   - `MaintenanceMiddleware` : page d'entretien si le mode urgence est actif ;
   - `AccountGateMiddleware` : demande un compte pour tout, **sauf** les préfixes de `PUBLIC_PREFIXES` (`/static/`, `/connexion/`, `/inscription/`, `/confidentialite/`, `/createurs/`, `/sante/`, `/admin/`, …). **Pour rendre une page publique, ajouter son préfixe ici.**
   - `InterfaceLanguageMiddleware`, `PresenceMiddleware` (vu pour la dernière fois), `AdminLoginThrottleMiddleware`, `SecurityHeadersMiddleware` ;
   - `accounts.middleware.TwoFactorMiddleware` : exige le code 2FA de l'admin.
3. `config/urls.py` envoie vers les urls de l'application (ex. `feed/urls.py`).
4. La **vue** (`views.py`) lit/écrit avec les modèles et rend un **gabarit** (`render`), ou renvoie du JSON.
5. La réponse revient avec les en-têtes de sécurité.

## 4. Base de données

- Une seule base PostgreSQL (Neon). Tables créées par les **migrations** quand elles existent, sinon par des fonctions `ensure_…` appelées par les vues (ex. `ensure_postview_table()` dans `feed/createurs.py`, `ensure_tables()` / `ensure_monitor_tables()` dans `accounts`).
- `build.sh` lance à chaque déploiement `makemigrations accounts chat feed stories links notifications directory` puis `migrate` : toute modification de `models.py` est donc appliquée au déploiement suivant.
- Cache : table `lineup_cache` (DatabaseCache), partagée par les 2 processus.
- Stockage des fichiers : `STORAGES["default"]` = `config.media_storage.MediaStorage` (Supabase) si les clés sont renseignées, sinon `config.db_storage.DatabaseStorage`.
- **Quota Neon gratuit : 5 Go de transfert par mois.** Les statistiques du tableau de bord font des comptages ; rester économe (pas de boucles de requêtes par publication).

## 5. Conventions et pièges à connaître

- **Tout en français** : noms de variables, fonctions, modèles, messages. Les accents sont indispensables (UTF-8).
- **Une seule admin** : `_staff_only(request)` en tête de chaque vue d'administration (lève `Http404`).
- **Réglages administrateur** : `setting_get(clé, défaut)` / `setting_set(clé, valeur)` dans `accounts/monitoring.py` (table `MonitorSetting`). Exemples : `createurs_actif`, `createurs_prix_1..3`.
- **Pages publiques** : passer par `AccountGateMiddleware.PUBLIC_PREFIXES`.
- **Icônes** : symboles `#i-…` de `base.html` pour le site ; `#ix-…` de `_insights_icons.html` pour les écrans « Insights ».
- **Design Insights** : ajouter `{% include "accounts/_insights_css.html" %}` et `{% include "accounts/_insights_icons.html" %}` puis envelopper la page dans `<div class="ix">…</div>` (en-tête `ix-top`, onglets `ix-nav`, tuiles `ix-kpi`, cartes `ix-card`, listes `ix-list`).
- **Appels** : WebRTC en maillage maison. Ne pas remettre Jitsi (retiré le 25/12/2026).
- **Comptes de démonstration** : `secure_demo` les désactive ; ils ne servent plus à se connecter en production.
- **Aucun secret dans le dépôt** : `DJANGO_SECRET_KEY`, `DATABASE_URL`, clés S3/Supabase/Brevo… sont des variables d'environnement Render (ou saisies dans l'admin → Stockage/Emails).
- **CSS parfois dans le gabarit** : plusieurs pages portent un bloc `<style>` inline, hérité de l'historique. C'est accepté ; ne pas casser les classes existantes.

## 6. Ajouter une fonctionnalité — liste de contrôle

1. Modèle dans `<app>/models.py` (ou table créée par `ensure_…` si l'existant fonctionne ainsi).
2. Vue dans `<app>/views.py` + route nommée dans `<app>/urls.py`.
3. Gabarit qui hérite de `base.html` (mobile d'abord, Samsung / taille WhatsApp).
4. Accès : `@login_required` pour les membres, `_staff_only` pour l'admin, préfixe dans `PUBLIC_PREFIXES` si public.
5. Réglages éventuels par `setting_get` / `setting_set`.
6. Mettre à jour `CLAUDE.md`, `docs/PASSATION.md` (journal daté en tête) et, si la structure change, ce guide.
7. Envoyer sur `main` → Render déploie seul. Vérifier `/sante/` et la page en ligne ; dire à l'utilisateur ce qui change et le lien à tester.

## 7. Commandes et déploiement

- `pip install -r requirements.txt`, `python manage.py migrate`, `python manage.py seed_demo`, `python manage.py runserver` (développement local).
- `python manage.py migrer_medias` : recopier les anciens fichiers vers Supabase ; `python manage.py reset_2fa` : réinitialiser le code à deux facteurs.
- `build.sh` (exécuté par Render) : installation, `makemigrations`, `migrate`, table de cache, superutilisateur, `collectstatic`, `sync_schema.py`, `secure_demo`.
- Variables d'environnement principales : `DJANGO_SECRET_KEY`, `DATABASE_URL`, `DJANGO_DEBUG` (absent = False), clés Supabase/S3, Brevo/Gmail, VAPID (push).
- Sauvegarde : `.github/workflows/backup.yml` chaque nuit.

## 8. Sécurité en place

Code 2FA obligatoire pour l'administrateur ; limitation des tentatives de connexion (cache partagé) ; blocage d'adresses et journal de sécurité (`SecurityEvent`, `BlockedIP`) ; mots de passe hachés avec Argon2id (`PASSWORD_HASHERS`, repli PBKDF2) ; en-têtes de sécurité — dont `Content-Security-Policy` (scripts et styles du site seulement, images https/data/blob, cadre interdit), `Cross-Origin-Opener-Policy` et `Cross-Origin-Resource-Policy` (middleware `SecurityHeadersMiddleware`) ; chiffrement de bout en bout des discussions privées : clé publique de chaque appareil sur `/discussions/cle/` (la clé privée ne quitte jamais le téléphone), textes stockés sous la forme `lu1:…` illisibles pour le serveur (`chat/chiffrement.py`, `static/js/e2ee.js`) ; groupes, pièces jointes et appels pas encore chiffrés ; code de récupération choisi par l'utilisateur dans Paramètres → « Chiffrement des messages » : sa phrase (≥ 8 caractères) sert à dériver une clé PBKDF2-SHA-256 (200 000 itérations) qui chiffre en AES-GCM la clé privée, sauvegarde `LUSB1.` stockée côté serveur dans la table `chat_cle_secours` (`static/js/e2ee_code_perso.js`, `enregistrer_secours`/`lire_secours` dans `chat/chiffrement.py`, vues `e2ee_secours_enregistrer`/`e2ee_secours_lire`) ; l'ancien code généré `LUSC1.` (`static/js/e2ee_secours.js`) n'est plus proposé à l'écran ; groupes : clé de message aléatoire enveloppée pour chaque membre (préfixe `lu3:`, JSON) ; pièces jointes : clé de fichier aléatoire enveloppée par membre, préfixe `lu4:` dans le corps du message (`validate_upload_chiffre` côté serveur, `LineupE2EE.media` à l'affichage) ; mode maintenance d'urgence ; journal de surveillance et relevés de service (`MonitorEvent`, `ServiceSample`) ; journal d'activité quotidienne (`DailyActivity`).

## 9. Limites connues (à lire avant de promettre)

- Render gratuit : le site s'endort après ~15 min sans visite et met ~1 min à se réveiller.
- Neon gratuit : 5 Go de transfert/mois — surveiller l'usage (`/administration/base-de-donnees/`).
- Les migrations ne sont pas toutes versionnées : certaines tables sont créées à l'exécution par `ensure_…`. À garder en tête avant toute réinitialisation de base.
- Tests automatisés rares (quelques-uns dans `feed/tests.py`).
- Le programme Créateurs : comptage des vues depuis le 25/12/2026 seulement ; récompenses versées à la main par l'administrateur.
- Code de récupération choisi par l'utilisateur : une phrase courte ou devinable peut être retrouvée par essais ; PBKDF2 200 000 itérations protège la sauvegarde mais ne remplace pas une phrase longue et unique.

## 10. Historique des évolutions

Voir la section « Journal des évolutions » de `docs/PASSATION.md` (entrée la plus récente en haut).
