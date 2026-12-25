"""Configuration de LineUp : réseau social sous forme de messagerie."""
import os
from pathlib import Path
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_list(name, default=""):
    return [item.strip() for item in os.environ.get(name, default).split(",") if item.strip()]


SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "").strip()
DEBUG = env_bool("DJANGO_DEBUG", False)
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-insecure-change-me"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY manquant dans les variables d'environnement.")
# Envoi de plusieurs photos d'un coup : on laisse de la place au serveur.
DATA_UPLOAD_MAX_NUMBER_FILES = 40
DATA_UPLOAD_MAX_MEMORY_SIZE = 80 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 3 * 1024 * 1024

# Ouverture de LineUp avec tres peu de donnees : pages compressees et reponses allegees.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 2000

ALLOWED_HOSTS = env_list("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")

CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS", "")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "accounts",
    "chat",
    "feed",
    "stories",
    "links",
    "notifications",
    "directory",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "config.middleware.IntrusionShieldMiddleware",
    "config.middleware.MonitorMiddleware",
    "config.middleware.MaintenanceMiddleware",
    "config.middleware.AccountGateMiddleware",
    "config.middleware.InterfaceLanguageMiddleware",
    "config.middleware.PresenceMiddleware",
    "config.middleware.AdminLoginThrottleMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "accounts.middleware.TwoFactorMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

# Derrière Cloudflare (ou tout autre proxy), l'adresse réelle du visiteur
# arrive dans l'en-tête CF-Connecting-IP. Activé par USE_CLOUDFLARE_IP=1.
if env_bool("USE_CLOUDFLARE_IP"):
    MIDDLEWARE.insert(1, "config.middleware.CloudflareRealIPMiddleware")

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "chat.context_processors.badges",
                "accounts.context_processors.ui_language",
                "accounts.context_processors.email_status",
                "accounts.context_processors.monitor_badge",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ---------------------------------------------------------------------------
# Base de données : DATABASE_URL (Neon, Supabase, Render Postgres...) en priorité.
# Sans DATABASE_URL, on retombe sur POSTGRES_* puis sur SQLite locale.
# ---------------------------------------------------------------------------
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

# Aucun identifiant de base de donnees n'est stocke dans le code.
# En production, DATABASE_URL doit etre defini dans les variables Render.
if not DATABASE_URL:
    DATABASE_URL = os.environ.get("NEON_DATABASE_URL", "").strip()
if not DATABASE_URL and not DEBUG:
    raise RuntimeError("DATABASE_URL manquant dans les variables d'environnement.")


def _database_from_url(url):
    parsed = urlparse(url)
    scheme = parsed.scheme.split("+")[0].lower()
    if scheme in {"postgres", "postgresql", "pgsql"}:
        options = {}
        sslmode = os.environ.get("DB_SSLMODE", "require").strip()
        if sslmode:
            options["sslmode"] = sslmode
        return {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": unquote((parsed.path or "/").lstrip("/")),
            "USER": unquote(parsed.username or ""),
            "PASSWORD": unquote(parsed.password or ""),
            "HOST": parsed.hostname or "",
            "PORT": str(parsed.port or 5432),
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": options,
        }
    if scheme in {"sqlite", "sqlite3"}:
        path = unquote((parsed.path or "").lstrip("/")) or "db.sqlite3"
        return {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / path,
        }
    raise ValueError(f"Schéma de base de données non géré : {parsed.scheme}")


if DATABASE_URL:
    DATABASES = {"default": _database_from_url(DATABASE_URL)}
elif os.environ.get("POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["POSTGRES_DB"],
            "USER": os.environ.get("POSTGRES_USER", "lineup"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", ""),
            "HOST": os.environ.get("POSTGRES_HOST", "db"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# Cache partagé entre les processus Gunicorn (limitation des tentatives de connexion).
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "lineup_cache",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Africa/Conakry"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    "default": {"BACKEND": "config.db_storage.DatabaseStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ---------------------------------------------------------------------------
# Fichiers envoyés (photos, vidéos, notes vocales) : stockage S3 compatible,
# par exemple Cloudflare R2, Supabase Storage ou Backblaze B2.
# Activé dès que S3_BUCKET_NAME est renseigné, sinon disque local.
# ---------------------------------------------------------------------------
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME", "").strip()

if S3_BUCKET_NAME:
    try:
        import storages  # noqa: F401  (paquet django-storages)
    except ImportError:
        storages = None
    if storages is not None:
        INSTALLED_APPS.append("storages")
        AWS_ACCESS_KEY_ID = os.environ.get("S3_ACCESS_KEY_ID", "").strip()
        AWS_SECRET_ACCESS_KEY = os.environ.get("S3_SECRET_ACCESS_KEY", "").strip()
        AWS_STORAGE_BUCKET_NAME = S3_BUCKET_NAME
        AWS_S3_ENDPOINT_URL = os.environ.get("S3_ENDPOINT_URL", "").strip()
        AWS_S3_REGION_NAME = os.environ.get("S3_REGION", "auto").strip() or "auto"
        AWS_S3_ADDRESSING_STYLE = os.environ.get("S3_ADDRESSING_STYLE", "path").strip()
        AWS_QUERYSTRING_AUTH = env_bool("S3_QUERYSTRING_AUTH", False)
        AWS_S3_FILE_OVERWRITE = False
        AWS_DEFAULT_ACL = None
        S3_PUBLIC_DOMAIN = os.environ.get("S3_PUBLIC_DOMAIN", "").strip()

        s3_options = {
            "bucket_name": S3_BUCKET_NAME,
            "region_name": AWS_S3_REGION_NAME,
            "endpoint_url": AWS_S3_ENDPOINT_URL or None,
            "addressing_style": AWS_S3_ADDRESSING_STYLE,
            "querystring_auth": AWS_QUERYSTRING_AUTH,
            "file_overwrite": False,
            "default_acl": None,
        }
        if S3_PUBLIC_DOMAIN:
            s3_options["custom_domain"] = S3_PUBLIC_DOMAIN

        STORAGES["default"] = {
            "BACKEND": "config.media_storage.MediaStorage",
            "OPTIONS": s3_options,
        }
        if S3_PUBLIC_DOMAIN:
            MEDIA_URL = f"https://{S3_PUBLIC_DOMAIN}/"
        elif AWS_S3_ENDPOINT_URL and "amazonaws.com" not in AWS_S3_ENDPOINT_URL:
            MEDIA_URL = f"{AWS_S3_ENDPOINT_URL.rstrip('/')}/{S3_BUCKET_NAME}/"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "inbox"
LOGOUT_REDIRECT_URL = "login"

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# ---------------------------------------------------------------------------
# Sécurité derrière Cloudflare : Cloudflare termine le HTTPS puis transmet la
# requête. Ces réglages permettent à Django de reconnaître le HTTPS et de
# poser des cookies sécurisés. Toujours activables/désactivables par variables.
# ---------------------------------------------------------------------------
USE_X_FORWARDED_HOST = True
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_SSL_REDIRECT = env_bool("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", not DEBUG)
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_REDIRECT_EXEMPT = [r"^sante/$"]
SECURE_HSTS_SECONDS = int(os.environ.get("DJANGO_HSTS_SECONDS", "0" if DEBUG else "31536000") or 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = SECURE_HSTS_SECONDS > 0
SECURE_HSTS_PRELOAD = False

# ---------------------------------------------------------------------------
# Envoi d'e-mails (réinitialisation du mot de passe, alertes).
# La configuration (adresse Gmail + code d'application) se fait dans LineUp :
# Administration → E-mails. Le backend lit la base ; sans configuration, aucun
# e-mail n'est envoyé et aucune erreur ne survient.
# ---------------------------------------------------------------------------
EMAIL_BACKEND = "config.mail_backend.LineUpEmailBackend"
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "").strip() or "LineUp <no-reply@lineup.local>"
EMAIL_TIMEOUT = 15
EMAIL_CONFIGURED = False
