"""
Django settings for labtrace project.
Fully offline configuration: no CDN, no external services.
"""

import logging
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

load_dotenv(BASE_DIR / ".env")

def _env_bool(name, default=False):
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


# --- Core ---------------------------------------------------------------
SECRET_KEY = os.getenv(
    "SECRET_KEY",
    "django-insecure-change-me-before-any-real-deployment",
)
DEBUG = _env_bool("DEBUG", default=True)
ALLOWED_HOSTS = [
    host.strip()
    for host in os.getenv("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if host.strip()
]
CSRF_TRUSTED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CSRF_TRUSTED_ORIGINS", "").split(",")
    if origin.strip()
]

_render_host = os.getenv("RENDER_EXTERNAL_HOSTNAME", "").strip()
if _render_host or os.getenv("RENDER"):
    for _host in (_render_host, ".onrender.com"):
        if _host and _host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(_host)
    for _origin in (
        f"https://{_render_host}" if _render_host else "",
        "https://*.onrender.com",
    ):
        if _origin and _origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(_origin)

# --- Production Security (gated by DEBUG so local HTTP keeps working) ---
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = _env_bool("SECURE_SSL_REDIRECT", default=not DEBUG)
SECURE_HSTS_SECONDS = int(
    os.getenv("SECURE_HSTS_SECONDS", "31536000" if not DEBUG else "0")
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS", default=not DEBUG
)
SECURE_HSTS_PRELOAD = _env_bool("SECURE_HSTS_PRELOAD", default=not DEBUG)
SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", default=not DEBUG)
CSRF_COOKIE_SECURE = _env_bool("CSRF_COOKIE_SECURE", default=not DEBUG)
AUTH_RATE_LIMIT_MAX_ATTEMPTS = int(os.getenv("AUTH_RATE_LIMIT_MAX_ATTEMPTS", "5"))
AUTH_RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "300"))

# --- Applications -------------------------------------------------------
INSTALLED_APPS = [
    # Django Default Apps
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Custom Modular Apps
    "authentication",
    "users",
    "access_logging",
    "equipment",
    "incidents",
    "dashboard",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # RBAC middleware is added in the 'users' app step:
    "users.middleware.RoleBasedAccessMiddleware",
]

ROOT_URLCONF = "labtrace.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "labtrace.wsgi.application"
ASGI_APPLICATION = "labtrace.asgi.application"

# --- Database (Supabase PostgreSQL primary, SQLite fallback) ------------
def _sqlite_database(base_dir):
    return {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": base_dir / "db.sqlite3",
    }


def _parse_postgres_url(raw_url, default_sslmode, connect_timeout):
    parsed = urlparse((raw_url or "").strip())
    if parsed.scheme not in ("postgres", "postgresql") or not parsed.hostname:
        return None
    query = parse_qs(parsed.query)
    sslmode = query.get("sslmode", [default_sslmode])[0] or default_sslmode
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": unquote(parsed.path.lstrip("/")) or "postgres",
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname,
        "PORT": str(parsed.port or 5432),
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        "OPTIONS": {
            "sslmode": sslmode,
            "connect_timeout": connect_timeout,
        },
    }


def _build_postgres_database(default_sslmode, connect_timeout):
    for env_key in ("DATABASE_URL", "CONNECTION_STRING"):
        raw_url = os.getenv(env_key, "").strip()
        if raw_url:
            parsed = _parse_postgres_url(raw_url, default_sslmode, connect_timeout)
            if parsed is not None:
                return parsed

    host = os.getenv("DB_HOST", "").strip()
    user = os.getenv("DB_USER", "").strip()
    if not host or not user:
        return None

    name = (
        os.getenv("DB_NAME", "").strip()
        or os.getenv("Database", "").strip()
        or "postgres"
    )
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": name,
        "USER": user,
        "PASSWORD": os.getenv("DB_PASSWORD", ""),
        "HOST": host,
        "PORT": os.getenv("DB_PORT", "5432").strip() or "5432",
        "CONN_MAX_AGE": int(os.getenv("DB_CONN_MAX_AGE", "60")),
        "OPTIONS": {
            "sslmode": default_sslmode,
            "connect_timeout": connect_timeout,
        },
    }


def _is_postgres_reachable(pg_config, timeout):
    try:
        import psycopg

        options = pg_config.get("OPTIONS", {})
        conn = psycopg.connect(
            host=pg_config["HOST"],
            port=pg_config.get("PORT", "5432"),
            dbname=pg_config["NAME"],
            user=pg_config["USER"],
            password=pg_config["PASSWORD"],
            sslmode=options.get("sslmode", "require"),
            connect_timeout=timeout,
        )
        conn.close()
        return True
    except Exception as exc:
        logging.getLogger("labtrace.database").warning(
            "PostgreSQL unreachable (%s); falling back to local SQLite.",
            exc,
        )
        return False


def _select_database(base_dir):
    if _env_bool("USE_SQLITE", default=False):
        return _sqlite_database(base_dir)
    connect_timeout = int(os.getenv("DB_CONNECT_TIMEOUT", "3"))
    default_sslmode = os.getenv("DB_SSLMODE", "require").strip() or "require"
    pg_config = _build_postgres_database(default_sslmode, connect_timeout)
    if pg_config is None:
        return _sqlite_database(base_dir)
    if _is_postgres_reachable(pg_config, connect_timeout):
        return pg_config
    return _sqlite_database(base_dir)


USE_SQLITE = _env_bool("USE_SQLITE", default=False)
DB_CONNECT_TIMEOUT = int(os.getenv("DB_CONNECT_TIMEOUT", "3"))
DB_SSLMODE = os.getenv("DB_SSLMODE", "require").strip() or "require"
DATABASES = {"default": _select_database(BASE_DIR)}

# Lab rooms offered in the check-in form. Edit to match your lab.
LAB_LOCATIONS = [
    "Computer Lab 1",
    "Computer Lab 2",
    "Networking Lab",
    "Electronics Lab",
    "Research Lab",
]

# --- Authentication -----------------------------------------------------
AUTH_USER_MODEL = "authentication.User"

# Institutional email domains allowed for registration (used by validator)
ALLOWED_EMAIL_DOMAINS = ["cit.edu"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 8},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "authentication:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "authentication:login"

# --- Email (Brevo HTTPS API -> SMTP -> console prod fallback -> filebased dev) -
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "").strip()
EMAIL_HOST = os.getenv("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_USE_TLS = _env_bool("EMAIL_USE_TLS", default=True)
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_TIMEOUT = int(os.getenv("EMAIL_TIMEOUT", "10"))
DEFAULT_FROM_EMAIL = os.getenv("DEFAULT_FROM_EMAIL", "labtrace@localhost")
EMAIL_FILE_PATH = BASE_DIR / "sent_emails"

if os.getenv("EMAIL_BACKEND", "").strip():
    EMAIL_BACKEND = os.getenv("EMAIL_BACKEND").strip()
elif BREVO_API_KEY:
    EMAIL_BACKEND = "labtrace.email_backends.BrevoHTTPSEmailBackend"
elif EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
elif not DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"

# --- Internationalization ----------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Manila"
USE_I18N = True
USE_TZ = True

# --- Static & Media (WhiteNoise compressed static serving) --------------
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedStaticFilesStorage",
    },
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Messages -----------------------------------------------------------
from django.contrib.messages import constants as messages  # noqa: E402

MESSAGE_TAGS = {
    messages.DEBUG: "debug",
    messages.INFO: "info",
    messages.SUCCESS: "success",
    messages.WARNING: "warning",
    messages.ERROR: "error",
}