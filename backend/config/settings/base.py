from datetime import timedelta
from pathlib import Path
from decouple import config, Csv

BASE_DIR = Path(__file__).resolve().parent.parent.parent
SECRET_KEY = config("SECRET_KEY")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost", cast=Csv())

INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "rest_framework", "corsheaders", "django_filters", "drf_spectacular",
    *[f"apps.{a}" for a in (
        "core", "users", "organizations", "directory", "map", "events", "memberships",
        "partnerships", "news", "press", "newsletter", "contact", "documents", "campaigns", "charters", "billing")],
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates", "DIRS": [], "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages"]},
}]
DATABASES = {"default": {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": config("POSTGRES_DB"), "USER": config("POSTGRES_USER"),
    "PASSWORD": config("POSTGRES_PASSWORD"), "HOST": config("POSTGRES_HOST", default="postgres"),
    "PORT": config("POSTGRES_PORT", default="5432"),
}}
AUTH_USER_MODEL = "users.User"
LANGUAGE_CODE = "fr"
TIME_ZONE = "Africa/Dakar"
USE_I18N = True
USE_TZ = True
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
MAX_UPLOAD_MB = config("MAX_UPLOAD_MB", default=5, cast=int)

CORS_ALLOWED_ORIGINS = config("CORS_ALLOWED_ORIGINS", default="", cast=Csv())
CSRF_TRUSTED_ORIGINS = config("CSRF_TRUSTED_ORIGINS", default="", cast=Csv())



REST_FRAMEWORK = {
    # Les espaces Membres et Coordination déclarent leur propre authentification (session) ; le reste de l'API est public en lecture.
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": (
        "rest_framework.pagination.PageNumberPagination"
    ),
    "PAGE_SIZE": 12,
    "DEFAULT_SCHEMA_CLASS": (
        "drf_spectacular.openapi.AutoSchema"
    ),
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "120/min",
        "form": "10/hour",
        "login": "20/hour",
    },
    "COERCE_DECIMAL_TO_STRING": False,
}
SPECTACULAR_SETTINGS = {"TITLE": "Urban Hub Connect API", "VERSION": "1.0.0"}

EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = config("EMAIL_HOST", default="")
EMAIL_PORT = config("EMAIL_PORT", default=587, cast=int)
EMAIL_HOST_USER = config("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = config("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = True
# Reçoit la copie des messages du formulaire Contact.
CONTACT_RECIPIENT = config("CONTACT_RECIPIENT", default="coordination@urbanhubconnect.com")

REST_FRAMEWORK["COERCE_DECIMAL_TO_STRING"] = False
# Emprise géographique acceptée (Sénégal) : détecte les latitudes/longitudes inversées.
GEO_BOUNDS = {"lat_min": 12.0, "lat_max": 17.0, "lon_min": -18.0, "lon_max": -11.0}

# Expéditeur de tous les e-mails du site (confirmations, badges, invitations, rappels).
DEFAULT_FROM_EMAIL = config("DEFAULT_FROM_EMAIL", default=EMAIL_HOST_USER or "coordination@urbanhubconnect.com")

SITE_URL = config("SITE_URL", default="https://www.urbanhubconnect.com").rstrip("/")


# Campagnes d'e-mails de la Coordination : envoyées par un service dédié (Brevo, relais SMTP), jamais par coordination@.
CAMPAIGN_EMAIL_HOST = config("CAMPAIGN_EMAIL_HOST", default="")          # smtp-relay.brevo.com
CAMPAIGN_EMAIL_PORT = config("CAMPAIGN_EMAIL_PORT", default=587, cast=int)
CAMPAIGN_EMAIL_USER = config("CAMPAIGN_EMAIL_USER", default="")          # identifiant SMTP fourni par Brevo
CAMPAIGN_EMAIL_PASSWORD = config("CAMPAIGN_EMAIL_PASSWORD", default="")  # clé SMTP Brevo
CAMPAIGN_FROM_EMAIL = config("CAMPAIGN_FROM_EMAIL", default="Urban Hub Connect <infos@urbanhubconnect.com>")
CAMPAIGN_REPLY_TO = config("CAMPAIGN_REPLY_TO", default=CONTACT_RECIPIENT)  # les réponses des partenaires arrivent à la Coordination
CAMPAIGN_DAILY_LIMIT = config("CAMPAIGN_DAILY_LIMIT", default=280, cast=int)  # sous le plafond de l'offre gratuite de Brevo

# Itinéraires de la Cartographie du Hub (openrouteservice.org, clé gratuite). Vide : seuls les liens Google Maps / Waze / Plans.
ORS_API_KEY = config("ORS_API_KEY", default="")
ORS_BASE_URL = config("ORS_BASE_URL", default="https://api.heigit.org/openrouteservice")
