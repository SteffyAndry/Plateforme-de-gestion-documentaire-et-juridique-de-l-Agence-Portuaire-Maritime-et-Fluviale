from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

# --- Noyau ---
SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=[])
# À mettre à True en production, derrière Nginx qui gère TLS et écrase X-Forwarded-Proto.
HTTPS = env.bool("DJANGO_HTTPS", default=False)
CSRF_TRUSTED_ORIGINS = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "apps.indexation",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.accounts",
    "apps.referentiels",
    "apps.ged",
    "apps.juridique",
    "apps.workflow",
    "apps.ia",
    "apps.publication",
    "apps.audit",
    "apps.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.EntetesSecurite",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

# --- Base de données (compte applicatif : DML uniquement) ---
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME"),
        "USER": env("DB_USER"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
        "CONN_MAX_AGE": 60,
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Mots de passe ---
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 4},
    },
    {"NAME": "apps.accounts.validators.LongueurMaximaleValidator", "OPTIONS": {"max_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
    {"NAME": "apps.accounts.validators.DiversiteCaracteresValidator", "OPTIONS": {"minimum": 4}},
]

# --- Utilisateur personnalisé (défini avant la première migration) ---
AUTH_USER_MODEL = "accounts.Utilisateur"

AUTHENTICATION_BACKENDS = [
    "apps.accounts.backends.BackendAvecExpiration",
]

# --- Verrouillage après échecs de connexion répétés (voir accounts/verrouillage.py) ---
VERROUILLAGE_MAX_ECHECS = 5
VERROUILLAGE_DUREE_MINUTES = 15

# --- Sessions : expiration après 30 min d'inactivité ---
SESSION_COOKIE_AGE = 60 * 30
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = HTTPS
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = HTTPS

# --- En-têtes de sécurité (config/middleware.py) ---
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
# Console d'administration Django : fermée hors développement (CDC §22, §41).
# Réouverture exceptionnelle en production : JDOC_ADMIN_DJANGO=true dans le .env.
ADMIN_DJANGO_ACTIVE = DEBUG or env.bool("JDOC_ADMIN_DJANGO", default=False)
# Second facteur TOTP des comptes administrateurs.
# L'obligation reste désactivée par défaut.
MFA_ADMIN_OBLIGATOIRE = env.bool("JDOC_MFA_OBLIGATOIRE", default=False)
MFA_CLE = env("JDOC_MFA_CLE", default="")
JDOC_PURGE_HMAC_KEY_FILE = env("JDOC_PURGE_HMAC_KEY_FILE", default="")

# Recherche : nombre de correspondances (les plus récentes) pour lesquelles le classement sur le
# contenu indexé est calculé. Les autres restent classées sur le titre et les métadonnées.
# Le nombre de résultats et la pagination ne changent pas. Minimum : 1.
JDOC_RECHERCHE_PLAFOND_PERTINENCE = max(1, env.int("JDOC_RECHERCHE_PLAFOND_PERTINENCE", default=300))

import sys

if "test" in sys.argv:
    # Les tests activent eux-mêmes le second facteur (override_settings) : le .env ne doit pas les fausser.
    MFA_ADMIN_OBLIGATOIRE = False

# --- Erreurs et journalisation applicative (CDC §23, §28, §41 ; config/erreurs.py) ---
CSRF_FAILURE_VIEW = "config.erreurs.csrf_refuse"
LOG_DIR = Path(env("JDOC_LOG_DIR", default=str(BASE_DIR.parent / "logs")))
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
        "fichier": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_DIR / "jdoc.log"),
            "maxBytes": 10 * 1024 * 1024,
            "backupCount": 10,
            "encoding": "utf-8",
            "delay": True,
            "formatter": "standard",
        },
    },
    "loggers": {
        "jdoc": {"handlers": ["console", "fichier"], "level": "INFO", "propagate": False},
        "apps": {"handlers": ["console", "fichier"], "level": "INFO", "propagate": False},
        "django.request": {"handlers": ["console", "fichier"], "level": "ERROR", "propagate": False},
        "django.security": {"handlers": ["console", "fichier"], "level": "WARNING", "propagate": False},
    },
}

# --- DRF : refus par défaut, limitation de débit ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentification.SessionAvecSecondFacteur",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "EXCEPTION_HANDLER": "config.erreurs.gestionnaire_exceptions",
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        "user": "600/min",
        "login": "10/min",
    },
}

# --- Production (HTTPS derrière Nginx) ---
if HTTPS:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = [
        "rest_framework.renderers.JSONRenderer",
    ]

# --- Internationalisation ---
LANGUAGE_CODE = "fr"
TIME_ZONE = "Indian/Antananarivo"
USE_I18N = True
USE_TZ = True

# --- Fichiers statiques ---
STATIC_URL = "static/"

# --- Dépôt de fichiers (cahier des charges §24) ---
# Les originaux sont stockés hors du dossier du code et ne sont jamais servis directement :
# tout téléchargement passe par l'API, qui vérifie les droits.
STOCKAGE_ROOT = Path(env("JDOC_STOCKAGE_ROOT", default=str(BASE_DIR.parent / "stockage")))
DEPOT_TAILLE_MAX_OCTETS = 100 * 1024 * 1024
DEPOT_ZIP_MAX_OCTETS = 1024 * 1024 * 1024
# Extensions acceptées (liste configurable, §12.2)
DEPOT_EXTENSIONS = [
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods",
    ".png", ".jpg", ".jpeg", ".gif", ".tif", ".tiff", ".webp", ".bmp", ".txt",
]
# Analyse antivirus : le chemin du fichier est ajouté en dernier argument.
# Code de retour 0 = sain, 1 = infecté, autre = erreur (le fichier est refusé).
# Production : JDOC_ANTIVIRUS_COMMANDE=clamscan,--no-summary (liste séparée par des virgules)
# Vide = aucune analyse (développement uniquement).
DEPOT_ANTIVIRUS_COMMANDE = env.list("JDOC_ANTIVIRUS_COMMANDE", default=[])

# --- OCR (cahier des charges §16) ---
# Chemin de tesseract.exe (vide = « tesseract » dans le PATH) et dossier des modèles de langue.
OCR_TESSERACT_COMMANDE = env("JDOC_TESSERACT", default="")
OCR_TESSDATA_DIR = env("JDOC_TESSDATA_DIR", default="")
OCR_LANGUES = env("JDOC_OCR_LANGUES", default="fra")
OCR_RESOLUTION_DPI = 300
OCR_PAGES_MAX = 300
OCR_DELAI_PAGE_SECONDES = 300

# --- Notifications et e-mail (cahier des charges §29) ---
# Développement : les e-mails s'affichent dans le terminal du serveur.
# Production : JDOC_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend et les paramètres SMTP.
NOTIFICATIONS_EMAIL_ACTIVES = env.bool("JDOC_NOTIFICATIONS_EMAIL", default=False)
EMAIL_BACKEND = env("JDOC_EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("JDOC_EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("JDOC_EMAIL_PORT", default=25)
EMAIL_HOST_USER = env("JDOC_EMAIL_USER", default="")
EMAIL_HOST_PASSWORD = env("JDOC_EMAIL_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("JDOC_EMAIL_TLS", default=False)
DEFAULT_FROM_EMAIL = env("JDOC_EMAIL_EXPEDITEUR", default="jdoc@apmf.local")
# Adresse publique du site, utilisée dans les liens des e-mails.
SITE_URL = env("JDOC_SITE_URL", default="http://localhost:5173")
# --- Liens de définition / réinitialisation du mot de passe : valables 2 jours, usage unique ---
PASSWORD_RESET_TIMEOUT = 2 * 24 * 60 * 60
