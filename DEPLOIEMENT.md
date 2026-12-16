# LineUp — garder les données et passer sous Cloudflare

## 1. Pourquoi tout disparaît aujourd'hui

L'offre gratuite de Render utilise un disque temporaire. À chaque redéploiement
ou redémarrage, la base SQLite `db.sqlite3` et le dossier `media/` sont
effacés : comptes, publications, photos et messages repartent de zéro.

La correction tient en deux services externes, tous deux gratuits :

- une vraie base PostgreSQL (Neon) pour les comptes et les textes ;
- un stockage de fichiers compatible S3 (Cloudflare R2) pour les photos,
  vidéos et notes vocales.

Le code les utilise automatiquement dès que les variables ci-dessous existent,
et continue de fonctionner en local sans elles.

## 2. Base de données durable — Neon

1. Va sur neon.tech, « Sign in with GitHub », puis « Create project ».
2. Choisis la région la plus proche (Frankfurt ou Paris).
3. Copie la chaîne de connexion (« Connection string »), du type
   `postgresql://user:motdepasse@ep-xxx.eu-central-1.aws.neon.tech/neondb?sslmode=require`.
4. Sur Render, service **lineup** → onglet **Environment** → **Add Environment Variable** :
   - clé : `DATABASE_URL`
   - valeur : la chaîne copiée
5. Enregistre : Render redéploie, les migrations créent les tables dans Neon.

Les données survivent ensuite à tous les redémarrages et redéploiements.

## 3. Fichiers durables — Cloudflare R2

1. Tableau de bord Cloudflare → **R2** → **Create bucket**, nom `lineup-media`.
2. Dans le bucket, active l'accès public (« Public access » → r2.dev) et note
   l'adresse `https://pub-xxxxxxxx.r2.dev`.
3. **Manage R2 API Tokens** → **Create API token**, permission
   « Object Read & Write », limité à ce bucket. Note l'Access Key ID et le
   Secret Access Key (le secret ne s'affiche qu'une fois).
4. Sur Render, ajoute ces variables :

```
S3_BUCKET_NAME=lineup-media
S3_ENDPOINT_URL=https://<IDENTIFIANT_COMPTE>.r2.cloudflarestorage.com
S3_ACCESS_KEY_ID=...
S3_SECRET_ACCESS_KEY=...
S3_REGION=auto
S3_PUBLIC_DOMAIN=pub-xxxxxxxx.r2.dev
S3_QUERYSTRING_AUTH=0
```

R2 exige une carte bancaire à l'activation, même pour rester dans le gratuit
(10 Go offerts). Sans carte, Supabase Storage ou Backblaze B2 utilisent
exactement les mêmes variables.

## 4. Cloudflare (sécurité, HTTPS, anti-attaques)

Cloudflare ne peut pas protéger une adresse `*.onrender.com` : il faut ton
propre nom de domaine.

1. Achète un domaine (Cloudflare Registrar le vend au prix coûtant, ou chez
   n'importe quel registrar) puis ajoute-le dans Cloudflare (offre gratuite).
2. Chez le registrar, remplace les serveurs DNS par ceux donnés par Cloudflare.
3. Dans **DNS**, crée `www` en CNAME vers `lineup-66lo.onrender.com`,
   proxy activé (nuage orange). Pour la racine, utilise un CNAME aplati vers
   la même cible.
4. Dans **SSL/TLS** : mode « Full (strict) », « Always Use HTTPS » activé,
   TLS minimum 1.2.
5. Dans **Security** : Bot Fight Mode, règles WAF managées, et éventuellement
   une limite de débit sur `/connexion/` et `/inscription/`.
6. Sur Render, mets à jour :

```
DJANGO_ALLOWED_HOSTS=lineup.tondomaine.com,.onrender.com
DJANGO_CSRF_TRUSTED_ORIGINS=https://lineup.tondomaine.com
USE_CLOUDFLARE_IP=1
```

Django reconnaît alors le HTTPS transmis par Cloudflare, pose des cookies
sécurisés et voit l'adresse réelle des visiteurs (en-tête CF-Connecting-IP).

## 5. Vérifier

- `https://lineup-66lo.onrender.com/sante/` doit répondre
  `{"status": "ok", "database": "ok"}`.
- Crée un compte, publie une photo, puis lance un redéploiement : le compte et
  la photo doivent toujours être là.

## 6. Rappel

L'offre gratuite Render endort le site après 15 minutes sans visite, premier
chargement lent. Cloudflare garde la protection, mais un service payant
(7 $/mois) reste la seule façon de supprimer cette veille.
