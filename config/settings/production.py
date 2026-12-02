"""
Settings for the real server. Select them with:  DJANGO_SETTINGS_MODULE=config.settings.production
Everything that differs between computers is read from the environment (.env), never written here.
"""
import os

from .base import *  # noqa: F401,F403
from .base import env_list


def env_bool(name, default):
    return os.getenv(name, str(default)).strip().lower() in ("1", "true", "yes", "on")


DEBUG = False

# ---------------------------------------------------------------- HTTPS
SECURE_SSL_REDIRECT = env_bool("DJANGO_SSL_REDIRECT", True)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")  # nginx tells Django the request was https
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.getenv("DJANGO_HSTS_SECONDS", "0"))  # raise it only after HTTPS works
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
CSRF_TRUSTED_ORIGINS = env_list("DJANGO_CSRF_TRUSTED_ORIGINS")

# ---------------------------------------------------------------- Shared cache
# The login, sign-up and payment limits and the M-Pesa token are kept in the cache. With several
# server processes they must share it, so the cache lives in the database.
# Create its table once:  python manage.py createcachetable
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "django_cache",
    }
}

# ---------------------------------------------------------------- Logging
# Write to the console: systemd keeps it (read it with: journalctl -u cafeteria-web).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": os.getenv("DJANGO_LOG_LEVEL", "INFO")},
}

# ---------------------------------------------------------------- Static files (admin site CSS)
# Collected here by:  python manage.py collectstatic --noinput   (nginx serves this folder)
STATIC_ROOT = BASE_DIR / "staticfiles"  # noqa: F405
