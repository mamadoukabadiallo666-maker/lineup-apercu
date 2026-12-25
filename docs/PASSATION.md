# LineUp — état du projet et journal de passation

Dernière mise à jour : 25/12/2026 (appels de groupe audio/vidéo, stockage des médias sur Supabase, retrait de la page temporaire « Pays », Programme Créateurs).

## Vision

Réseau social guinéen et ouest-africain : discussions façon WhatsApp, fil et fonctionnalités façon Facebook, léger et pensé mobile. But : un service fiable, simple pour l'utilisateur, autonome techniquement, avec une administration complète réservée au seul administrateur (2FA obligatoire). Nom toujours écrit « LineUp ». Interface française, accents corrects, dernier carré de texte : l'utilisateur est non technique, lui expliquer simplement.

## Architecture et production

- Django 5 + PostgreSQL (Neon), hébergé sur Render (offre gratuite), code sur GitHub privé.
- Site : https://lineup-66lo.onrender.com — santé : /sante/.
- Push sur main = déploiement automatique Render en environ une minute. Vérifier après : /sante/ doit répondre status ok, database ok.
- Marqueur public de version : https://lineup-66lo.onrender.com/static/lu-surveillance.txt (contient « LineUp surveillance active 2026-12-23 »).
- Base gratuite Neon : 5 Go de transfert/mois ; 83 % utilisés le 22/12/2026 (4,2 Go). Taille de la base suivie par ServiceSample (seuil 500 Mo, alerte à 80 %).
- Sauvegarde : chaque nuit vers 3 h, dumpdata complet compressé .json.gz envoyé par e-mail (Gmail via Brevo) en plusieurs parties .txt. La restauration se fait depuis Administration → Surveillance en déposant le fichier reçu.
- Médias : les nouveaux fichiers partent sur Supabase Storage (config/media_storage.py, compatible S3) dès que l'administrateur a collé ses clés dans /administration/stockage/ ; les anciens fichiers restent dans Neon (StoredFile) et restent lisibles. Copie des anciens médias : commande python manage.py migrer_medias. Application Android : APK LineUp 1.8 sur le dépôt lineup-android.

## Fonctionnalités en service (23/12/2026)

- Comptes : inscription, connexion (limitation des essais), 2FA obligatoire pour le staff, mot de passe oublié par e-mail, profil, amis, recherche, blocage, signalement.
- Fil : publications texte/photo/vidéo/note vocale, audience publique/amis/privée, 6 réactions, commentaires, partages, enregistrements. Fil vivant façon Facebook : toucher l'icône « Fil » actualise et remonte en haut, glisser vers le bas actualise, les nouvelles publications arrivent seules (pastille « N nouvelles publications » quand on lit plus bas), défilement infini pour les plus anciennes, ordre du plus récent au plus ancien.
- Statuts 24 h, Reels, vidéos jusqu'à 120 Mo, directs avec rediffusion.
- Messagerie : discussions privées et groupes (rôles, description, invitation, muet, réponses, réactions, épinglage, « en train d'écrire », ✓✓ Vu), pièces jointes.
- Appels audio/vidéo à deux, et appels de groupe audio/vidéo (depuis le 25/12/2026) : n'importe quel membre touche l'icône téléphone ou caméra du groupe ; tous les autres membres reçoivent une sonnerie dans LineUp (« Rejoindre le groupe » / « Refuser ») et une notification avec bouton ; un bandeau « Rejoindre l'appel » reste en haut de la discussion tant que la salle est active ; micro, caméra, Quitter ; le créateur peut terminer l'appel pour tout le monde. Le son et l'image passent directement entre les téléphones (WebRTC en maillage) ; LineUp ne sert qu'à les mettre en relation. Jitsi a été retiré.
- Pages, événements, marketplace, notifications internes et push Android (Firebase), son LineUp.
- Administration : statistiques (pays, actifs 1/7/30 j, courbe 14 j), globe 3D, e-mails, notifications push, sauvegarde, base de données, sécurité, surveillance.
- Bouclier de sécurité dans le middleware : blocage IP, anti-force brute, scans, injections, rafales, exfiltration, pages 404 en série ; alerte e-mail + notification ; journal des incidents avec source/appareil/défense.
- Surveillance complète (livrée le 23/12/2026, commit 12759f5 puis marqueur daabb6) : centre d'alertes avec compteur dans le menu, modération, sessions actives, erreurs 500 et requêtes lentes (> 2,5 s) via MonitorMiddleware, journal des actions admin, relevés de service toutes les 5 min (disponibilité 7 j, latence, taille base), mode urgence, restauration de sauvegarde, export CSV.

## Routes utiles

- /sante/ → {status: ok, database: ok, engine: postgresql, persistent: true}
- /admin/ → administration Django
- /administration/statistiques/ + /globe/ + /pays/<code>/ + /jour/<date>/
- /administration/emails/, /administration/notifications/, /administration/sauvegarde/
- /administration/base-de-donnees/ et /administration/base-de-donnees/services/ (JSON)
- /administration/securite/
- /administration/surveillance/ et /administration/surveillance/export/ (CSV)
- /administration/stockage/ → Stockage des photos (Supabase)
- /createurs/ → page publique du Programme Créateurs (principe, montants, classement du mois) ; /administration/createurs/ → réglages et classement (staff)
- /discussions/<pk>/appel-groupe/ → salle d'appel de groupe ; /appels/groupe/<salle>/(etat|signal|quitter|refus|fin)/ ; /appels/groupe/sonnerie/

## Limites connues

- Domaine personnalisé + Cloudflare non achetés.
- Render gratuit : veille après 15 min sans visite, réveil ~1 min ; UptimeRobot surveille /sante/ toutes les 5 min.
- Quota Neon élevé le 22/12/2026 (83 %) : économiser les transferts (photos en cache, sauvegarde moins fréquente, vidéos non préchargées).
- Test d'alerte e-mail non fiable : s'appuyer sur les notifications internes/push et le centre d'alertes.
- Restauration possiblement longue (fichier volumineux, timeout 60 s).
- Le CUA (navigation navigateur de Twin) a une limite temporaire ; vérifier le déploiement avec /sante/ et le marqueur statique suffit pour le code public.
- Appels de groupe : maillage direct entre téléphones (WebRTC), prévu pour de petits groupes ; la qualité dépend de la connexion de chaque participant.
- Stockage : les fichiers déjà dans Neon ne sont pas copiés automatiquement sur Supabase (commande migrer_medias).

## Journal des évolutions

### 25/12/2026 — Code de récupération choisi par l'utilisateur (remplace le code généré)
- Demande : la personne choisit elle-même son code de récupération (une phrase qu'elle retiendra) pour ne plus dire qu'elle a oublié un code généré par LineUp.
- static/js/e2ee_code_perso.js (remplace à l'écran static/js/e2ee_secours.js, qui reste dans le dépôt) : champ « Mon code de récupération » + bouton « Créer ma sauvegarde » (#e2ee-code-perso, #e2ee-creer) et champ + bouton « Utiliser ce code sur cet appareil » (#e2ee-code-restaure, #e2ee-restaurer).
- Création : la phrase (au moins 8 caractères) passe par PBKDF2-SHA-256 (200 000 itérations, sel aléatoire de 16 octets) et donne une clé AES-GCM 256 qui chiffre la clé privée ECDH de l'appareil ; la sauvegarde est envoyée (POST) sous la forme « LUSB1. » + JSON {s, i, c} ; le serveur ne voit ni la phrase ni la clé en clair.
- Restauration : GET de la sauvegarde, dérivation de la clé avec la phrase saisie, déchiffrement AES-GCM ; en cas de succès, clé privée et clé publique remises dans le stockage local puis rechargement de la page ; phrase fausse → « Code incorrect ».
- chat/chiffrement.py : ensure_secours_table (table chat_cle_secours : user_id PK, blob, mise_a_jour), enregistrer_secours(user_id, blob), lire_secours(user_id).
- chat/views.py : e2ee_secours_enregistrer (POST, connecté ; blob doit commencer par LUSB1. et faire ≤ 8000 caractères) et e2ee_secours_lire (GET, connecté). chat/urls.py : discussions/cle/secours/ et discussions/cle/secours/lire/.
- templates/accounts/settings.html : section « Chiffrement des messages » réécrite (choisir sa phrase, créer la sauvegarde, nouvel appareil), script e2ee_code_perso.js?v=1.
- Limites (à dire honnêtement) : une phrase courte ou devinable peut être retrouvée par essais ; la sauvegarde est liée au compte qui l'a créée ; l'ancien code généré LUSC1. n'est plus affiché à l'écran ; les messages déjà envoyés en clair restent en clair.

### 25/12/2026 — Chiffrement de bout en bout des pièces jointes de discussion
- static/js/e2ee.js (v3) : ajout du préfixe « lu4: » et des fonctions chiffrerFichier / media. Le fichier est chiffré sur le téléphone (clé de message aléatoire AES-GCM, enveloppes ECDH par membre) avant l'envoi ; le corps du message porte « lu4: » + JSON des enveloppes (bulle masquée à l'affichage) ; à l'affichage chaque média (img.attachment-image, video.attachment-video, audio.wa-voice-audio, a.attachment, a.attach-download) est récupéré, déchiffré et remplacé par une URL blob.
- config/uploads.py : validate_upload_chiffre (contrôle du type annoncé et de la taille seulement) ; chat/views.py send_message : si POST « chiffre »=1 → validate_upload_chiffre ; chat/chiffrement.py PREFIXES et chat/models.py CHIFFRE_PREFIXES acceptent « lu4: ».
- templates/chat/conversation.html : envoyerChiffre chiffre le fichier de FormData puis pose chiffre=1 ; LineupE2EE.media(wrap, m.body, m.author_id) après appendMessage ; e2ee.js?v=3.
- Limites : un membre sans clé → envoi en clair comme avant ; pas de vignette avant la fin du déchiffrement ; déchiffrement en mémoire (gros fichiers plus lents à afficher) ; les photos envoyées avant cette version restent non chiffrées.

### 25/12/2026 — Chiffrement de bout en bout des discussions de groupe (texte)
- static/js/e2ee.js (v2) : en groupe, une clé de message aléatoire (AES-GCM 256) est créée par message puis enveloppée pour chaque membre (ECDH P-256 + AES-GCM) ; format « lu3: » + JSON {v, iv, c, k:{user_id: enveloppe}}.
- templates/chat/conversation.html : data-membres sur #messages, data-auteur sur chaque .msg, appendMessage transmet m.author_id, e2ee.js?v=2 ; chat/chiffrement.py : PREFIXES = ("lu1:", "lu3:") ; chat/models.py : Message.CHIFFRE_PREFIXES.
- Limites : si un membre n'a pas encore de clé (jamais ouvert LineUp depuis la mise à jour), le message part en clair comme avant ; pièces jointes (photos, notes vocales, vidéos) pas encore chiffrées.

### 25/12/2026 — Code de récupération du chiffrement (changer d'appareil)
- templates/accounts/settings.html : nouvelle section « Chiffrement des messages » dans les Paramètres (bouton « Afficher mon code de récupération », zone « Nouvel appareil » pour coller un code) + static/js/e2ee_secours.js.
- Principe : le téléphone exporte sa clé privée (PKCS#8) dans un code préfixé LUSC1. à conserver hors du téléphone ; sur un nouvel appareil, coller le code remplace la clé locale, la page se recharge et e2ee.js republie la clé publique. Sans ce code, un nouvel appareil ne lit pas les anciens messages chiffrés. (Remplacé le 25/12/2026 par le code choisi par l'utilisateur, préfixe LUSB1., voir l'entrée la plus récente.)
- Limites : le code n'est pas protégé par un mot de passe (à garder secret) ; il ne restaure que la clé de l'appareil qui l'a créé ; les messages restent lisibles si la clé publique du correspondant n'a pas changé depuis.

### 25/12/2026 — Chiffrement de bout en bout des discussions privées (v1)
- Principe : chaque téléphone crée sa paire de clés (ECDH P-256 puis AES-GCM) dans le navigateur avec WebCrypto ; la clé privée reste dans le stockage local de l'appareil, seule la clé publique est envoyée. LineUp ne voit que des textes chiffrés « lu1:… ».
- Nouveaux fichiers : chat/chiffrement.py (table chat_cle_publique créée par ensure_cle_publique_table, préfixe lu1:, aperçu « Message chiffré ») et static/js/e2ee.js.
- chat/views.py : vues e2ee_cle_publique (POST /discussions/cle/) et e2ee_cle_utilisateur (GET /discussions/cle/<user_id>/) ; _serialize reply_to et texte de notification passent par apercu() ; chat/urls.py : deux adresses.
- chat/models.py : Message.est_chiffre et Message.apercu. Templates : conversation.html (data-peer/data-moi sur #messages, script e2ee.js, envoi chiffré dans sendForm, déchiffrement des bulles à l'affichage et au polling, citations et épinglé masqués) et inbox.html (aperçu masqué).
- Portée v1 : discussions privées, texte seulement. Les groupes, pièces jointes, notes vocales et appels ne sont pas encore chiffrés.
- Limites : une clé par appareil ; sur un autre téléphone ou navigateur les messages chiffrés sont illisibles (« illisible sur cet appareil ») ; pas de sauvegarde de clé ; si le contact n'a pas encore de clé, le message part en clair comme avant et le chiffrement démarre dès qu'il ouvre une discussion sur un appareil compatible.

### 25/12/2026 — Blindage : mots de passe Argon2, politique CSP, isolation des fenêtres
- requirements.txt : ajout d'argon2-cffi. config/settings.py : PASSWORD_HASHERS avec Argon2id en premier (recommandation OWASP), repli automatique sur PBKDF2 si le module manque ; les anciens hachages restent valables et passent à Argon2 à la connexion suivante.
- config/middleware.py (SecurityHeadersMiddleware) : en-tête Content-Security-Policy (scripts et styles uniquement du site, images https/data/blob, interdiction d'afficher le site dans un cadre étranger), Cross-Origin-Opener-Policy same-origin, Cross-Origin-Resource-Policy same-origin, worker-src.
- Toujours en attente (à faire avec l'administrateur) : nom de domaine derrière Cloudflare, audit de sécurité externe, chiffrement de bout en bout des messages.

### 25/12/2026 — Guide du développeur accessible dans l'administration (sans passer par GitHub)
- accounts/views.py : vue admin_guide (réservée au staff par _staff_only) ; accounts/urls.py : /administration/guide/ (name admin_guide).
- templates/accounts/admin_guide.html (nouveau) : le guide en page « LineUp Insights » (même style sombre que l'administration) — en une minute, organigramme du dépôt, rôle de chaque partie, trajet d'une visite, base de données et fichiers, conventions et pièges, liste de contrôle pour ajouter une fonctionnalité, commandes et déploiement, limites connues.
- templates/base.html : entrée « Guide du développeur » dans la section administrateur du menu.
- Limite : la page reprend le contenu du guide ; si docs/GUIDE_DEVELOPPEUR.md change, penser à mettre la page à jour (ou l'inverse).

### 25/12/2026 — Guide du développeur : organigramme complet du code
- docs/GUIDE_DEVELOPPEUR.md (nouveau) : prise en main pour un développeur Python/Django — en une minute (stack, dépôt, déploiement), organigramme du dépôt dossier par dossier, rôles des 8 applications, liste des modèles par application, parcours d'une requête (middlewares), base de données et stockage, conventions et pièges (français, _staff_only, PUBLIC_PREFIXES, setting_get/setting_set, design Insights, WebRTC sans Jitsi, aucun secret dans le dépôt), liste de contrôle pour ajouter une fonctionnalité, commandes et variables d'environnement, sécurité en place, limites connues.
- CLAUDE.md : section « Documents du projet » ajoutée et rappel que le guide est tenu à jour avec PASSATION.md.
- Règle : à chaque changement, mettre à jour CLAUDE.md, docs/PASSATION.md et docs/GUIDE_DEVELOPPEUR.md si la structure change.

### 25/12/2026 — « Mes statistiques » habillé comme l'administration + situation de chaque membre au Programme Créateurs
- feed/createurs.py : ma_situation(user) donne la position du membre dans le classement du mois : rang, points, vues, commentaires, réactions, récompense éventuelle, points manquants pour le podium (3e place), progression vers le podium, membre juste devant.
- accounts/views.py : profile_dashboard ajoute « createurs » au contexte (ma_situation(request.user), sans bloquer la page en cas d'erreur).
- templates/accounts/profile_dashboard.html : refonte complète au style « LineUp Insights » de l'administration (en-tête, onglets, tuiles KPI, tuiles de chiffres, graphique des 7 jours, listes) et nouveau bloc « Programme Créateurs » : ma position, podium ou retard à combler, récompense prévue, rappel des règles, lien vers le classement public.
- templates/accounts/profile_dashboard_detail.html : pages de détail (publications, réactions, abonnés, activité…) habillées du même style Insights.
- Limites : le rang ne concerne que le mois en cours ; « pas encore classé » veut dire aucune publication publique ce mois-ci. Aucune migration.

### 25/12/2026 — Programme Créateurs : vues comptées et classement mensuel
- feed/models.py : modèle PostView (post, viewer, day), contrainte unique_post_view_day : une seule vue par personne et par publication et par jour.
- feed/createurs.py : bornes_du_mois, mois_en_francais, montant_lisible, classement (publications publiques du mois ; points = 1 × vue + 3 × commentaire reçu + 1 × réaction reçue ; égalité : vues puis commentaires), lire_reglages / enregistrer_reglages (réglages dans MonitorSetting : createurs_actif, createurs_prix_1, createurs_prix_2, createurs_prix_3 ; défaut : actif, 150 000 / 100 000 / 50 000 GNF).
- feed/views.py : _enregistrer_vues appelé dans _home_view, _feed_html (actualisation et suite), explore et post_detail ; vue publique createurs ; vue admin_createurs (staff uniquement, contrôle _staff_only local).
- feed/urls.py : /createurs/ (name createurs) et /administration/createurs/ (name admin_createurs).
- config/middleware.py : "/createurs/" ajouté à AccountGateMiddleware.PUBLIC_PREFIXES pour que la page soit lisible sans compte (comme /confidentialite/).
- templates/feed/createurs.html : page publique — principe (les commerces paient, LineUp récompense les 3 membres les plus vus et commentés), montants, façons de gagner des points, règles (gratuit, publications publiques, une récompense par personne et par mois, triche annulée, accord parental pour les mineurs), classement du mois.
- templates/feed/admin_createurs.html : réglages (programme actif, trois montants) et tableau des 20 premiers (publications, vues, commentaires, réactions, points, récompense).
- templates/base.html : liens « Programme Créateurs » (menu) et « Créateurs de LineUp » (section administrateur).
- Limites : le comptage des vues commence au déploiement (pas d'historique avant) ; les vues sont comptées quand la publication s'affiche dans le fil, dans Explorer ou est ouverte ; les commentaires de l'auteur sur ses propres publications comptent comme les autres ; les récompenses sont versées à la main par l'administrateur (Orange Money / MTN Money).
- Tests : /sante/ et /createurs/ à vérifier après déploiement ; aucune migration écrite à la main (build.sh génère la migration PostView).

### 25/12/2026 — Appels de groupe audio/vidéo (moteur LineUp) et barres fixes
- Dernier commit du jour sur main : d3ad1be.
- chat/models.py : GroupCall, GroupCallInvite, GroupCallMember, GroupCallSignal (salles d'appel de groupe, participants, signaux).
- chat/views.py : group_call, group_call_incoming, group_call_room, group_call_state, group_call_signal, group_call_leave, group_call_decline, group_call_end. Routes dans chat/urls.py : /discussions/<pk>/appel-groupe/, /appels/groupe/sonnerie/, /appels/groupe/<salle>/(etat|signal|quitter|refus|fin)/.
- static/js/group_calls.js et static/js/group_ring.js ; templates/chat/group_room.html.
- Fonctionnement : les icônes téléphone et caméra d'un groupe lancent une salle audio ou vidéo ; les autres membres reçoivent une sonnerie dans LineUp (« Rejoindre le groupe » / « Refuser ») et une notification avec bouton ; un bandeau « Rejoindre l'appel » reste en haut de la discussion tant que la salle est active ; micro, caméra, Quitter ; le créateur peut terminer pour tous. Le son et l'image passent directement entre les téléphones (WebRTC en maillage) ; le serveur ne sert qu'aux signaux.
- Un premier essai par Jitsi (25/12) a été retiré le jour même : plus aucune trace de Jitsi dans le code.
- Fil : la barre du haut (LineUp, recherche, notifications, menu) et la barre du bas restent fixes quand on fait défiler.
- Tests : appels vocaux et vidéo de groupe validés par l'utilisateur sur son téléphone à plusieurs participants ; /sante/ répond status ok, database ok.

### 25/12/2026 — Stockage des photos et vidéos sur Supabase, retrait de la page « Pays »
- Page temporaire /parametres/pays/ supprimée (route, vue et gabarit) ; le pays est de nouveau détecté automatiquement à l'inscription.
- config/media_storage.py : MediaStorage, SupabaseRestStorage (API REST Supabase), build_s3_storage, upload_bytes. Les nouveaux fichiers (photos, vidéos, notes vocales) partent sur Supabase Storage dès que l'administrateur a collé ses clés dans LineUp.
- accounts : vue admin_storage et gabarit templates/accounts/admin_storage.html à /administration/stockage/ (« Stockage des photos » : état, statistiques, réglage des clés).
- accounts/management/commands/migrer_medias.py : copie des anciens médias de Neon vers Supabase. Les anciennes pièces restent lisibles sans migration.
- Tests : « Stockage actif » confirmé dans LineUp ; /sante/ répond status ok, database ok. La copie des anciens médias se suit par le compteur restant dans /administration/stockage/.

### 24/12/2026 — LineUp en mode léger (peu de données)
- Demande : pouvoir ouvrir LineUp avec une très petite quantité de données.
- config/settings.py : ajout de GZipMiddleware, donc toutes les pages, styles et scripts partent compressés (souvent 70 à 80 % de moins). DATA_UPLOAD_MAX_NUMBER_FIELDS fixé à 2000.
- accounts/models.py : l'économie de données est activée par défaut pour les nouveaux comptes.
- build.sh : à chaque déploiement, l'économie de données est activée pour tous les comptes qui l'avaient désactivée (le réglage reste modifiable dans Paramètres → Données mobiles).
- feed/views.py : le fil charge 6 publications à l'ouverture au lieu de 10 ; les suivantes arrivent en défilant.
- Effet attendu : une page de fil passe d'environ 100 Ko de texte à 20-25 Ko, les photos ne se chargent qu'à l'écran et les vidéos seulement à la lecture.


### 24/12/2026 — Album : le nombre de photos comptait une de trop
- Cause du carré blanc sur une publication de 3 photos : templates/feed/_post.html utilisait le nombre de photos supplémentaires (post.gallery) pour choisir la grille, soit 2 au lieu de 3. La grille tombait donc sur « deux par ligne » et laissait une case vide.
- Correction : la grille utilise maintenant le total, photo principale comprise ({% with total=post.gallery|length|add:"1" %}). 3 photos = une grande et deux petites, 4 = 2×2, 5 à 7 = trois vignettes avec le voile « +N ».
- Règle : dans ce gabarit, toujours compter la photo principale avec les supplémentaires.


### 24/12/2026 — Album de 5 à 7 photos : trois visibles et « +N »
- Demande : sur une publication de 7 photos, n'en montrer que 3 et indiquer les 4 autres sur la troisième, comme Facebook.
- static/css/feed_fb.css : pour 5, 6 et 7 photos, trois vignettes carrées sur une ligne, les suivantes masquées (display:none, elles restent dans la page pour la visionneuse), et un voile « +N » sur la troisième vignette.
- templates/feed/_post.html : badge .fb-album-more affiché dès que la publication compte plus de 4 photos, avec le nombre de photos non visibles.
- L'aperçu avant envoi montre toujours toutes les photos choisies, pour pouvoir en retirer une.
- templates/base.html : feed_fb.css v10.


### 24/12/2026 — Style d'album demandé (référence Facebook)
- Référence envoyée : deux grandes photos en haut, trois plus petites en dessous.
- static/css/feed_fb.css : album et aperçu suivent ce schéma sur une grille de 12 colonnes — 2 photos = deux par ligne ; 3 = une grande à gauche et deux petites à droite ; 4 = 2×2 ; 5 = deux grandes en haut puis trois petites ; 6 = deux grandes puis quatre petites ; 7 = trois colonnes de vignettes carrées.
- static/js/uploads.js : la classe de grille de l'aperçu utilise le nombre réel de photos (1 à 7) au lieu d'un groupe « many ».
- templates/base.html : uploads.js v11, feed_fb.css v9.


### 24/12/2026 — Aperçu des photos dans la zone de publication
- Signalé : dans la zone de publication, les photos choisies apparaissaient en rectangles noirs avec un texte « Aperçu de la photo » (image non affichée).
- static/js/uploads.js : l'aperçu ne dépend plus des adresses temporaires (blob) mais lit directement le fichier (FileReader, data URL) ; si un format n'est pas affichable par le navigateur, la case affiche simplement « Photo » au lieu d'une icône cassée.
- static/css/feed_fb.css : grille d'aperçu façon Facebook — 1 photo en 4/3 pleine largeur, 2 photos côte à côte, 3 photos avec une grande à gauche et deux petites à droite, 4 photos en 2×2, 5 et plus en 3 colonnes, chaque case carrée avec une croix.
- Album du fil : 3 photos = une grande + deux petites, sans case vide.
- templates/base.html : uploads.js v10, feed_fb.css v8.


### 24/12/2026 — Pourquoi la case blanche restait (leçon)
- Erreur de ma part : le fichier static/css/feed_fb.css modifié n'avait pas été enregistré dans la variable utilisée pour publier ; le dépôt gardait donc l'ancienne grille grid alors que la page annonçait déjà la nouvelle version. La case blanche venait de là.
- Commit 836f6b6 : le vrai CSS (album en flexbox, sans case vide) est enfin publié, avec les versions de cache feed_fb.css v7 et uploads.js v9.
- feed/views.py : chaque photo passe maintenant par shrink_photo() avant enregistrement (allègement serveur) et la limite par photo monte à 25 Mo, comme partout ailleurs : une grosse photo n'est plus écartée.
- Règle : après toute modification d'un fichier statique, vérifier le contenu réellement publié (télécharger le fichier depuis le site) avant d'annoncer que c'est corrigé.


### 24/12/2026 — Carré blanc dans une publication de photos
- Le carré blanc venait d'une photo dont le fichier n'existait plus : la publication gardait une case réservée.
- feed/views.py : nouvelle fonction _photo_ok() qui vérifie que le fichier existe ; les photos sans fichier sont écartées de l'album, et si la photo principale a disparu c'est la première photo valide qui la remplace.
- templates/base.html : versions de cache portées à uploads.js v8 et feed_fb.css v6 pour forcer le téléphone à recharger.


### 24/12/2026 — Album sans case vide
- Signalé : avec 3 photos, une case blanche restait dans la grille de la publication.
- static/css/feed_fb.css : l'album passe en flexbox (2 photos = 2 par ligne, 3 et plus = 3 par ligne, la dernière ligne s'élargit) : plus aucune case vide quel que soit le nombre de photos.
- templates/feed/_post.html : une photo enregistrée sans fichier n'affiche plus d'image cassée.
- feed/views.py : post.gallery ignore désormais les photos sans fichier.
- templates/base.html : une image qui ne se charge pas est retirée de l'album au lieu de laisser un rectangle vide ; feed_fb.css en version 5.


### 24/12/2026 — Visionneuse : défiler d'une photo à l'autre
- Signalé : dans une publication à plusieurs photos, la visionneuse plein écran n'affichait qu'une photo, sans moyen de passer à la suivante.
- templates/base.html : la visionneuse retient toutes les photos de la publication (.fb-album), s'ouvre sur celle touchée, et permet de glisser le doigt à gauche ou à droite pour passer à la photo suivante ou précédente (seuil 45 px), avec un compteur « 2/3 » en haut et les flèches du clavier sur ordinateur. Les photos voisines sont préchargées.
- Le téléchargement et le zoom (pincement, double appui) continuent de fonctionner sur la photo affichée.
- Tests : ouvrir une publication de 3 puis 7 photos, glisser à gauche et à droite, vérifier le compteur et la fermeture par la croix.


### 24/12/2026 — Plusieurs photos : une seule publication, une seule grille
- Signalé : en choisissant beaucoup de photos, elles apparaissaient en blocs séparés au lieu d'une grille unique comme sur Facebook.
- static/js/uploads.js : les photos choisies sont maintenant réunies dans une seule grille d'aperçu (.up-grid) dans la zone de publication, avec une croix par photo ; une seule publication est envoyée avec toutes les photos.
- static/css/feed_fb.css : grille d'aperçu (1, 2, 3, 4, puis 3 colonnes au-delà) et style d'album pour 7 photos (.fb-album-7), qui manquait : sans lui, 7 photos s'empilaient en pleine largeur.
- templates/base.html : uploads.js v7, feed_fb.css v4.
- Tests : choisir 3, 5 puis 7 photos et vérifier qu'elles apparaissent en grille dans la publication, puis en grille dans le fil.


### 24/12/2026 — Correctif : publication de plusieurs photos en erreur 500
- Cause : les photos partaient du téléphone à leur taille d'origine (jusqu'à 25 Mo chacune). Avec plusieurs photos, l'envoi dépassait ce que le serveur gratuit peut traiter dans le délai d'un seul passage, d'où l'erreur 500.
- static/js/uploads.js : chaque photo est maintenant réduite sur le téléphone (1600 pixels de côté, JPEG 0,82) avant d'être ajoutée à la publication ; le serveur reçoit quelques centaines de kilooctets au lieu de plusieurs mégaoctets.
- feed/views.py : constantes MAX_ALBUM = 7 et MAX_PHOTO_BYTES = 15 Mo, une photo trop lourde ou illisible est ignorée sans faire échouer la publication, et l'écriture de l'album est protégée : si une photo échoue, les autres partent quand même.
- config/settings.py : DATA_UPLOAD_MAX_NUMBER_FILES = 40, DATA_UPLOAD_MAX_MEMORY_SIZE = 80 Mo, FILE_UPLOAD_MAX_MEMORY_SIZE = 3 Mo.
- templates/base.html : uploads.js en version 6 et feed_fb.css en version 3 pour forcer le rechargement.
- Tests : à refaire sur le téléphone (7 photos d'un coup). L'application 1.9 garde la sélection multiple ; le site fonctionne aussi dans Chrome.


### 24/12/2026 — Sondage retiré, choix de plusieurs photos réparé
- Sondage supprimé entièrement sur demande : bouton du compositeur, bloc question/réponses, affichage dans la publication, champs du formulaire, vue poll_vote et route de vote. Les modèles Poll/PollOption/PollVote restent déclarés dans feed/models.py mais ne sont plus utilisés : c'est volontaire, pour que la migration créée automatiquement au déploiement garde le même nom et ne tente pas de recréer les tables PostImage (sinon le build Render échoue). static/js/feed_poll.js neutralisé (gardé vide pour les pages en cache) et styles .fb-poll retirés de feed_fb.css.
- Photos multiples : le sélecteur du téléphone ne renvoie souvent qu'une photo à la fois. static/js/uploads.js garde maintenant chaque photo choisie et la réinjecte dans le champ image avec DataTransfer, donc on ajoute les photos une par une (7 au maximum), chaque vignette numérotée et retirable séparément. Le formulaire envoie alors toutes les photos et post_create crée l'album.
- templates/base.html : uploads.js passé en version 5 et feed_fb.css en version 2 pour forcer le rechargement sur les téléphones.
- Tests : /sante/ et pages publiques vérifiées ; contrôle visuel à faire sur le téléphone (choisir deux photos l'une après l'autre puis publier).


### 24/12/2026 (correctif urgent) — Erreur 500 du fil connecté
- Cause : feed/views.py appelait friend_ids_for(user) alors que accounts.models expose friend_ids(user). NameError dès qu'un membre ouvrait le fil, donc erreur 500 (les pages publiques et /sante/ restaient normales).
- Correctif : les deux appels (décorer les publications et suggestions « Personnes que vous pourriez connaître ») utilisent maintenant friend_ids(user).
- Leçon : après un déploiement, tester aussi une page connectée (fil) et pas seulement /connexion/ et /sante/.


### 24/12/2026 — Sondages et albums photo dans le fil (niveau Facebook)
- feed/models.py : nouveaux modèles PostImage (photos en plus, related_name extra_images), Poll, PollOption, PollVote (un seul vote par membre et par sondage).
- feed/forms.py : champs poll_question et poll_options (une réponse par ligne, 2 à 4), analyse poll_options_list(), validation d'un sondage valide et d'une publication qui ne contient qu'un sondage.
- feed/views.py : _enregistrer_photos et _enregistrer_sondage, post_create gère jusqu'à 7 photos (la première reste Post.image), nouvelle vue poll_vote (JSON : total, pourcentages, mon choix), _decorate remplit post.gallery, post.poll_options, post.poll_total et post.my_poll_option, préchargement extra_images et poll__options__votes dans _feed_queryset et post_detail.
- feed/urls.py : /fil/p/<pk>/sondage/<option_id>/ (poll_vote).
- templates/feed/_post.html : grille d'album .fb-album (2 à 6 photos, appui = plein écran) et carte de sondage avec barres de résultat, appui pour voter ou changer de vote.
- templates/feed/home.html : photos multiples dans le compositeur, bouton Sondage (icône i-chart) et bloc question/réponses repliable.
- static/js/feed_poll.js (nouveau) : vote sans rechargement, mise à jour des barres et du total, ouverture du bloc sondage. static/css/feed_fb.css (nouveau) : styles album, sondage et compositeur.
- static/js/uploads.js : aperçu de plusieurs photos avec compteur 1/4.
- templates/base.html : chargement de feed_fb.css et feed_poll.js.
- Tests : vérifiés au déploiement (routes, /sante/). À contrôler sur le téléphone : publier 3 photos, voter à un sondage, revenir sur le fil.
- Migration automatique par build.sh (makemigrations feed).


### 24/12/2026 — Fil façon Facebook : masquer, sourdine, suivre, suggestions et statuts
- feed/models.py : nouveaux modèles HiddenPost (publication masquée par un utilisateur) et MutedAuthor (sourdine de 30 jours). Migration créée automatiquement par build.sh (makemigrations feed).
- feed/services.py inchangé : le filtrage se fait dans `_feed_queryset`, donc le fil d'accueil, /fil/actualiser/ et /fil/suite/ respectent masquages et sourdines.
- feed/views.py : _display_name, _why_text (explication réelle de « Pourquoi je vois ceci »), _decorate enrichi (author_followed, author_is_friend, why_text), nouvelles vues hide_post, mute_author, report_post, _suggestions_for (personnes à connaître : même ville puis membres récents, hors amis, blocages et demandes en cours), _stories_bar (statuts du fil via stories.views).
- feed/urls.py : /p/<id>/masquer/, /p/<id>/sourdine/, /p/<id>/signaler/.
- templates/feed/_post.html : menu « … » façon Facebook (Enregistrer, Copier le lien, Suivre/Ne plus suivre, Pourquoi je vois ceci, Masquer, Sourdine 30 jours, Signaler, Supprimer), fenêtre « Pourquoi je vois cette publication », actions instantanées en JavaScript (la publication disparaît sans recharger).
- templates/feed/_suggestions.html (nouveau) : carte « Personnes que vous pourriez connaître » avec bouton Ajouter (demande d'ami réelle) et fermeture.
- templates/stories/_feed_bar.html (nouveau) : barre de statuts horizontale en haut du fil (mon statut ou créer un statut, statuts récents avec anneau vu/non vu).
- templates/feed/_feed_posts.html : insère les suggestions après la deuxième publication (jamais dans /fil/actualiser/ ni /fil/suite/).
- templates/feed/home.html : barre de statuts insérée sous la zone de publication.
- Suivre réutilise accounts.toggle_follow (notification comprise) ; signaler crée un Report sur l'auteur avec le numéro de publication, visible dans la modération.
- Tests : à faire sur le téléphone après déploiement (menu, masquage, sourdine, suggestions, barre de statuts). Aucune migration écrite à la main.

### 24/12/2026 — Fil d'actualité vivant, façon Facebook
- feed/views.py : requête de fil commune _feed_queryset, rendu partagé _feed_html, nouvelles vues feed_refresh (GET /fil/actualiser/?after=<id> → nombre + HTML des publications parues depuis) et feed_more (GET /fil/suite/?before=<id> → publications plus anciennes, 10 par page). _home_view expose top_id.
- feed/urls.py : routes feed_refresh et feed_more.
- templates/feed/_feed_posts.html (nouveau) : liste réutilisable des publications.
- templates/feed/home.html : fil enveloppé dans #luFeedStream (URLs, top_id, has_next), indicateur d'actualisation, indicateur de glissement, pastille des nouvelles publications, chargement au défilement, bouton d'actualisation dans l'en-tête, styles associés, chargement de static/js/feed_live.js.
- static/js/feed_live.js (nouveau) : actualisation au toucher de l'icône « Fil », glisser-pour-actualiser, contrôle des nouvelles publications toutes les 45 s et au retour sur l'onglet, pastille cliquable, défilement infini, conservation de la position de lecture quand des publications arrivent au-dessus.
- static/js/feed.js : initialisation répétable (data-fb-ready) et exposition window.LineUpFeed.init pour les publications ajoutées dynamiquement.
- templates/base.html : icônes i-refresh et i-arrow-up, repère data-feed-home sur l'onglet Fil.
- Tests : à vérifier sur le téléphone après déploiement (actualisation, pastille, défilement infini). Aucune migration nécessaire.

### 23/12/2026 — Surveillance complète de LineUp
- Commit 12759f5 : accounts/monitoring.py (journal, erreurs, mode urgence, restauration, quotas), MonitorMiddleware + MaintenanceMiddleware, modèles MonitorEvent/MonitorSetting/ServiceSample + champs acknowledged sur SecurityEvent, vue admin_monitor + export CSV, template admin_monitor.html, lien Surveillance avec compteur dans tous les menus admin, contexte monitor_badge, hook relevé de service dans base de données et services.
- Commit daabb6 : marqueur static/lu-surveillance.txt pour confirmer la mise en ligne.
- Tests : /sante/ répond ok ; marqueur 200 ; build Render réussi (site réimporté avec les vues). Page admin non testée visuellement sans le code 2FA du propriétaire.

### 23/12/2026 — Correctif test d'alerte et page Sécurité
- Commits 0320fea puis 9ce0503 : import get_mail_config corrigé, _safe_services, ensure_tables, admin_security fail-safe, résultat détaillé du test d'alerte sous le bouton (e-mail envoyé ou raison, notification créée ou raison).

### 23/12/2026 — Base de données et services
- 2047881 : page Base de données réelle (+ _readable_duration).
- ec37034 : section Services de LineUp en direct (Render, Neon, GitHub, Brevo, sauvegarde), rafraîchie toutes les 15 s.

### 22/12/2026 et avant
- Bouclier de sécurité (SecurityEvent, BlockedIP, IntrusionShieldMiddleware, page Sécurité) : commit cce7a14.
- Sauvegarde nocturne, statistiques + globe 3D, 2FA, notifications push, reels, statuts, directs, groupes, marketplace, etc. (voir historique GitHub).

## Règles de mise à jour de ce document

À chaque amélioration publiée par Twin ou par Claude : ajouter une nouvelle entrée en tête du journal (date, commit, contenu, fichiers, tests, limites) et mettre à jour Fonctionnalités / Limites / Routes si besoin. Ne jamais y écrire de mot de passe, de clé secrète ni d'adresse e-mail complète.
