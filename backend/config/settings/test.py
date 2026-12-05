import os
os.environ.setdefault("SECRET_KEY", "test-only-key")
for _k in ("POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD"):
    os.environ.setdefault(_k, "test")
from .base import *  # noqa
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
MEDIA_ROOT = BASE_DIR / "test_media"

REST_FRAMEWORK = {
    **REST_FRAMEWORK,
    "DEFAULT_THROTTLE_CLASSES": [],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "1000/min",
        "form": "1000/hour",
        "login": "1000/hour",
    },
}
# Fichiers privés des tests (Chartes signées, pièces) : jamais dans le dossier privé réel
PRIVATE_MEDIA_ROOT = BASE_DIR / "test_media" / "private"
