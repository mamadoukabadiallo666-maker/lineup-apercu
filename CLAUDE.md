# LineUp — mémoire et règles pour Claude Code

Ce fichier est lu automatiquement par Claude Code au démarrage. Lis-le en entier, puis consulte docs/PASSATION.md pour l'état détaillé et le journal des évolutions. Trois documents à tenir à jour à chaque changement : ce fichier, docs/PASSATION.md (état + journal) et docs/GUIDE_DEVELOPPEUR.md (organigramme complet du code, parcours d'une requête, conventions, pièges). Voir « Mise à jour obligatoire » en bas.

## Le projet et la vision

LineUp est un réseau social Django : messagerie proche de WhatsApp, fil et fonctionnalités proches de Facebook. Public : Guinée et Afrique de l'Ouest, mobile d'abord (Samsung, taille WhatsApp). Interface en français impeccable, accents corrects, UTF-8, mots simples pour l'utilisateur final.
Vision : un réseau simple, rapide, fiable et souverain ; hébergé gratuitement tant que possible ; administration autonome de l'administrateur (un seul compte staff, protégé par 2FA).
Marque : toujours écrire « LineUp » (L majuscule, U majuscule).

## Production

- Dépôt GitHub : mamadoukabadiallo666-maker/lineup-apercu, branche main, privé. C'est la source de vérité.
- Site : https://lineup-66lo.onrender.com — santé : /sante/ (JSON ok, database ok).
- Render (offre gratuite) déploie automatiquement à chaque push sur main. Ne jamais demander ni cliquer « Manual Deploy ».
- Base : Neon PostgreSQL. Le 22/12/2026 le transfert mensuel était à 83 % (4,2/5 Go). Surveiller.
- Android : APK LineUp 1.8, dépôt mamadoukabadiallo666-maker/lineup-android (WebView).
- build.sh : pip install, makemigrations (accounts chat feed stories links notifications directory), migrate, createcachetable, createsuperuser, collectstatic, sync_schema.py, secure_demo. Les migrations ne sont pas toutes versionnées : ne pas compter sur elles seules, les fonctions ensure_tables/ensure_monitor_tables créent tables et colonnes manquantes.
- gunicorn config.wsgi:application --workers 2 --timeout 60.

## Commandes locales (ordinateur)

    python -m venv .venv
    .venv\Scripts\activate        (Windows)   ou   source .venv/bin/activate   (Mac/Linux)
    pip install -r requirements.txt
    python manage.py migrate
    python manage.py runserver
    ouvrir http://127.0.0.1:8000

Ne jamais mettre de secret (.env, DATABASE_URL, clés Brevo/Neon/Render/Firebase) dans le dépôt. En local, utiliser SQLite ou une base de test, jamais la base de production pour des essais destructifs.

## Règles de travail

- Écrire directement dans le dépôt, un seul sujet à la fois, ne pas toucher à ce qui n'est pas demandé.
- Après chaque publication : dire ce qui change, donner le lien à tester.
- UI : réutiliser l'administration existante (templates/accounts/_insights_css.html, _insights_icons.html ; icônes #ix-shield, #ix-eye, #ix-activity, #ix-chart, #ix-layout, #ix-up, #ix-down, #ix-users, #ix-globe, #ix-gear, #ix-back, #ix-chev ; #ix-chat n'existe pas).
- Pages admin, statistiques, base de données, sécurité, surveillance : réservées au staff via _staff_only(request) sinon Http404.
- Fonctions réellement utiles, pas de maquette ; code protégé par try/except quand il touche à la surveillance pour ne jamais faire tomber le site.
- Valider avant de pousser : équilibre des balises Django, équilibre des parenthèses Python. Après déploiement vérifier /sante/ et la nouvelle page.
- Ne pas casser l'existant ; préférer les ajouts fail-safe et les tests en ligne.
- Fil d'actualité : menu « … » façon Facebook avec actions réelles — masquer (HiddenPost), sourdine 30 jours (MutedAuthor), suivre (accounts.toggle_follow), pourquoi je vois ceci (`post.why_text`), signaler (Report sur l'auteur). Masquages et sourdines sont exclus dans `_feed_queryset` : ne pas les contourner dans les vues du fil. Suggestions : `_suggestions_for` inséré par templates/feed/_feed_posts.html après la deuxième publication (jamais dans les réponses JSON d'actualisation). Barre de statuts : templates/stories/_feed_bar.html, alimentée par `_stories_bar`.
- Fil d'actualité : albums photo uniquement (le sondage a été retiré le 24/12/2026 sur demande). Modèle PostImage (related_name extra_images, 6 photos maximum en plus de la première) ; le compositeur envoie le champ image en multiple et static/js/uploads.js cumule les choix successifs dans le même champ via DataTransfer (le sélecteur Android ne renvoie souvent qu'une photo à la fois), avec aperçu numéroté 1/4 et retrait photo par photo. La première photo reste Post.image, les suivantes deviennent des PostImage, _decorate remplit post.gallery pour la grille (.fb-album-1 à .fb-album-6, static/css/feed_fb.css). Ne jamais casser l'affichage d'une publication à photo unique. Ne pas réintroduire de sondage sans demande explicite. La visionneuse plein écran (templates/base.html, #luLightbox) garde la liste des photos de la publication et permet de glisser d'une photo à l'autre ; toute nouvelle galerie doit garder l'attribut data-lightbox pour en profiter. Les photos choisies s'affichent dans une grille d'aperçu unique (aperçu par FileReader/data URL, jamais par URL blob) (.up-grid dans uploads.js et feed_fb.css) et partent dans une seule publication ; la classe de grille utilise le total des photos (photo principale + galerie) : le fil affiche 2 photos côte à côte, 3 en une grande + deux petites, et de 5 à 7 trois vignettes avec un voile « +N » sur la troisième (les autres restent dans la page pour la visionneuse) (.fb-album, .fb-album-N) qui ne laisse jamais de case vide, et les photos dont le fichier a disparu sont écartées côté serveur par _photo_ok() dans feed/views.py, et toute image d'album qui ne se charge pas est retirée par un écouteur d'erreur dans base.html, avec un style dédié pour 7 photos. LineUp est en mode léger : GZipMiddleware compresse toutes les réponses, l'économie de données est activée par défaut (Paramètres → Données mobiles) et le fil charge 6 publications à l'ouverture. Toute photo envoyée passe aussi par shrink_photo() côté serveur (feed/views.py) et la limite par photo est de 25 Mo. Les photos sont réduites dans le navigateur (static/js/uploads.js, 1600 px, JPEG 0,82) avant l'envoi : c'est ce qui évite l'erreur 500 quand on publie plusieurs photos. Côté serveur, MAX_ALBUM = 7 et MAX_PHOTO_BYTES = 15 Mo dans feed/views.py : ne jamais laisser une photo en échec annuler toute la publication. Les modèles Poll/PollOption/PollVote restent déclarés mais inutilisés : les garder, sinon la migration générée par build.sh change de nom et recrée les tables PostImage (échec de build).
- Fil d'actualité : comportement calqué sur Facebook, à conserver. Ordre du plus récent au plus ancien ; toucher l'icône « Fil » (attribut data-feed-home) actualise et remonte en haut ; glisser vers le bas actualise ; nouvelles publications contrôlées toutes les 45 s et signalées par la pastille #luNewPosts quand on lit plus bas ; défilement infini via /fil/suite/ ; actualisation via /fil/actualiser/?after=<id>. Ne pas réintroduire la pagination en boutons : elle est masquée quand le script est actif. Après toute insertion de publications en JavaScript, appeler window.LineUpFeed.init() (static/js/feed.js) pour garder réactions, commentaires et partages fonctionnels.

## Carte du code

- config/settings.py : réglages, MIDDLEWARE (IntrusionShield, Monitor, Maintenance…), cache DB, context processor monitor_badge.
- config/middleware.py : CloudflareRealIP, AdminLoginThrottle, SecurityHeaders, InterfaceLanguage, Presence, AccountGate, _security_counter, IntrusionShield, MonitorMiddleware, MaintenanceMiddleware.
- accounts/models.py : Profile, Follow, Friendship, Block, Report, StoredFile, DailyActivity, MailSettings, BackupRecord, SecurityEvent, BlockedIP, MonitorEvent, MonitorSetting, ServiceSample.
- accounts/views.py : connexion/2FA, statistiques, globe, e-mails, notifications push, sauvegarde, base de données (_lineup_services), sécurité (admin_security), surveillance (admin_monitor, admin_monitor_export), _staff_only.
- accounts/security.py : bouclier (détection, blocage IP, alertes e-mail + notification, LAST_ALERT_RESULT, ensure_tables).
- accounts/monitoring.py : ensure_monitor_tables, log_monitor, record_error, sample_service, maintenance_on/set_maintenance, restore_backup, QUOTA_BYTES = 500 Mo.
- accounts/backup.py : sauvegarde quotidienne (dumpdata gzip envoyée par e-mail en parties).
- notifications/ : notifications internes + push Android (Firebase).
- chat/models.py : Conversation, Participant, Message, MessageReaction, Call, GroupCall, GroupCallInvite, GroupCallMember, GroupCallSignal (appels de groupe).
- chat/views.py : discussions, groupes, messages + appels privés et appels de groupe (group_call, group_call_incoming, group_call_room, group_call_state, group_call_signal, group_call_leave, group_call_decline, group_call_end).
- static/js/group_calls.js et static/js/group_ring.js : salle d'appel de groupe (WebRTC en maillage) et sonnerie ; templates/chat/group_room.html.
- config/media_storage.py : stockage des médias sur Supabase Storage (MediaStorage, SupabaseRestStorage, build_s3_storage) ; réglage dans /administration/stockage/ (vue admin_storage, templates/accounts/admin_storage.html) ; commande accounts/management/commands/migrer_medias.py pour copier les anciens médias.
- templates/accounts/admin_*.html : écrans d'administration ; templates/base.html : menu LineUp.
- static/lu-surveillance.txt : marqueur de version déployée.

## Administration (staff uniquement)

- /admin/ (Django), /administration/statistiques/ (+ globe, pays, jour), /administration/emails/, /administration/notifications/, /administration/sauvegarde/, /administration/base-de-donnees/ (+ /services/), /administration/securite/, /administration/surveillance/ (+ /export/), /administration/stockage/ (stockage des photos sur Supabase).
- Surveillance : centre d'alertes (compteur dans le menu), modération des signalements (classer, avertir, désactiver/réactiver), sessions actives (déconnexion à distance), erreurs 500 et pages lentes (>2,5 s), journal des actions admin, disponibilité/latence/barres, taille base sur 500 Mo avec alerte à 80 %, mode urgence (page maintenance aux visiteurs, accès staff conservé), restauration d'une sauvegarde .txt/.gz/.json, export CSV.
- Sécurité : 9 règles du bouclier, blocages IP et déblocage, test d'alerte avec résultat détaillé (e-mail + notification).
- Base de données : état réel, latence, tables, lignes, taille, sauvegardes, services Render/Neon/GitHub/Brevo/sauvegarde (rafraîchi toutes les 15 s).

## Appels de groupe et stockage (livrés le 25/12/2026)

- Appels de groupe audio/vidéo : les icônes téléphone et caméra d'un groupe lancent une salle ; tous les autres membres reçoivent une sonnerie dans LineUp (« Rejoindre le groupe » / « Refuser ») et une notification avec bouton ; un bandeau « Rejoindre l'appel » reste en haut de la discussion tant que la salle est active ; micro, caméra, Quitter ; le créateur peut terminer pour tous. Le son et l'image passent directement entre les téléphones (WebRTC en maillage) ; le serveur ne sert qu'aux signaux. Jitsi a été retiré : ne pas le réintroduire.
- Stockage des médias : les nouveaux fichiers (photos, vidéos, notes vocales) partent sur Supabase Storage dès que l'administrateur a collé ses clés dans LineUp (/administration/stockage/) ; les anciens fichiers restent dans Neon (StoredFile) et restent lisibles ; commande migrer_medias pour les copier.
- Ne plus créer de page temporaire de réglage du pays : /parametres/pays/ a été supprimée le 25/12/2026 ; le pays est détecté automatiquement.

## Programme Créateurs (25/12/2026)

- Page publique /createurs/ (vue createurs dans feed/views.py, gabarit templates/feed/createurs.html ; ouverte sans compte par AccountGateMiddleware.PUBLIC_PREFIXES) : principe (les commerces partenaires paient, LineUp récompense les 3 membres les plus vus et commentés), montants, points, règles, classement du mois.
- Page administrateur /administration/createurs/ (vue admin_createurs, gabarit templates/feed/admin_createurs.html) : réglages (actif + trois montants, rangés dans MonitorSetting via setting_get/setting_set : createurs_actif, createurs_prix_1..3) et classement des 20 premiers. Réservée au staff.
- Modèle PostView (feed/models.py) : une vue par personne, par publication et par jour (unique_post_view_day). _enregistrer_vues (feed/views.py) est appelé dans _home_view, _feed_html, explore et post_detail. Ne jamais compter une vue sans passer par lui.
- Classement et calcul dans feed/createurs.py : points = 1 × vue + 3 × commentaire reçu + 1 × réaction reçue, publications publiques du mois seulement. Le classement est vide au départ ; le comptage commence au déploiement.
- Situation personnelle dans « Mes statistiques » (/tableau-de-bord/, vue profile_dashboard, réservé au membre connecté) : ma_situation(user) dans feed/createurs.py donne rang, points, vues, commentaires, réactions, récompense, retard sur le podium et progression. Le tableau de bord et ses pages de détail utilisent le design « LineUp Insights » (templates/accounts/_insights_css.html et _insights_icons.html), comme l'administration.
- Page « Guide du développeur » : /administration/guide/ (vue admin_guide, gabarit templates/accounts/admin_guide.html, staff uniquement) — accessible par le menu → Guide du développeur ; même contenu que docs/GUIDE_DEVELOPPEUR.md.
- Chiffrement de bout en bout des discussions privées (texte seulement, v1) : `chat/chiffrement.py` (table `chat_cle_publique` par ensure), vues `e2ee_cle_publique` / `e2ee_cle_utilisateur`, `static/js/e2ee.js`, préfixe `lu1:` ; ne jamais afficher le corps brut d'un message chiffré dans un aperçu (`Message.est_chiffre` / `apercu`).

## Limites connues et chantiers à venir

- Domaine personnalisé et Cloudflare : pas achetés à ce jour.
- Appels de groupe : maillage direct entre téléphones, prévu pour de petits groupes ; la qualité dépend de la connexion de chaque participant.
- Render gratuit s'endort après 15 min sans visite ; UptimeRobot appelle /sante/ toutes les 5 min. Passage payant « always on » non pris.
- Quota Neon 5 Go/mois : éviter les requêtes inutiles, surveiller le pourcentage.
- Le test d'alerte e-mail n'est pas le canal fiable ; s'appuyer sur le centre d'alertes interne et les notifications/push. La sauvegarde passe par le service e-mail.
- La restauration de sauvegarde peut dépasser 60 s sur un gros fichier (limite gunicorn).
- Le dépôt est privé ; ne jamais le rendre public sans prévenir l'utilisateur (cela peut couper Render).

## Mise à jour obligatoire (à faire à chaque changement)

1. Ajouter une ligne datée en tête du journal dans docs/PASSATION.md : date, numéro de commit, ce qui a changé, fichiers touchés, tests faits, limites ou risques.
2. Mettre à jour dans docs/PASSATION.md les sections « Fonctionnalités », « Limites connues » et « Routes » si le changement les concerne.
3. Si une nouvelle limite ou décision de vision apparaît, l'écrire ici aussi pour que la prochaine session Claude Code la connaisse immédiatement.
