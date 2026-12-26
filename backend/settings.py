"""
Django settings for Ajmal Kattichira Portfolio Backend.
Supports both local development (SQLite + local media) and Vercel serverless
production deployment (PostgreSQL via DATABASE_URL/POSTGRES_URL + Vercel Blob or /tmp fallback).
"""
import hashlib
import os
from pathlib import Path
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = bool(os.environ.get('VERCEL') or os.environ.get('VERCEL_ENV'))


def load_env_file(env_path: Path) -> None:
    """Lightweight .env loader (no external dependency required)."""
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_env_file(BASE_DIR / '.env.local')
load_env_file(BASE_DIR / '.env')


def env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.strip().lower() in ('1', 'true', 'yes', 'on')


def env_list(name: str, default: str = '') -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(',') if item.strip()]


DJANGO_ENV = os.environ.get('DJANGO_ENV', 'production' if IS_VERCEL else 'development').strip().lower()
DEBUG = env_bool('DJANGO_DEBUG', default=(not IS_VERCEL and DJANGO_ENV != 'production'))

SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or os.environ.get('SECRET_KEY')
if not SECRET_KEY:
    if IS_VERCEL:
        # Safe deterministic fallback so serverless deployment does not crash 500
        # before DJANGO_SECRET_KEY is configured in Vercel Environment Variables.
        seed = os.environ.get('VERCEL_PROJECT_ID') or os.environ.get('VERCEL_URL') or 'ajmal-portfolio-vercel'
        SECRET_KEY = hashlib.sha256(f'ajmal-portfolio::{seed}'.encode('utf-8')).hexdigest()
    else:
        raise RuntimeError(
            'DJANGO_SECRET_KEY is not set. Create a .env file from .env.example before running the server.'
        )

ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', 'localhost,127.0.0.1')
if IS_VERCEL:
    for host in ('.vercel.app', 'ajmalkattichira.in', 'www.ajmalkattichira.in'):
        if host not in ALLOWED_HOSTS:
            ALLOWED_HOSTS.append(host)
    vercel_url = os.environ.get('VERCEL_URL', '').strip()
    if vercel_url and vercel_url not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(vercel_url)

CSRF_TRUSTED_ORIGINS = env_list(
    'CSRF_TRUSTED_ORIGINS',
    'http://localhost:8000,http://127.0.0.1:8000,http://localhost:8001,http://127.0.0.1:8001',
)
CORS_ALLOWED_ORIGINS = env_list(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:8000,http://127.0.0.1:8000,http://localhost:8001,http://127.0.0.1:8001,https://www.ajmalkattichira.in,https://ajmalkattichira.in',
)
if IS_VERCEL:
    for origin in ('https://www.ajmalkattichira.in', 'https://ajmalkattichira.in', 'https://*.vercel.app'):
        if origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(origin)
    vercel_url = os.environ.get('VERCEL_URL', '').strip()
    if vercel_url:
        full_origin = f'https://{vercel_url}'
        if full_origin not in CSRF_TRUSTED_ORIGINS:
            CSRF_TRUSTED_ORIGINS.append(full_origin)
        if full_origin not in CORS_ALLOWED_ORIGINS:
            CORS_ALLOWED_ORIGINS.append(full_origin)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework',
    'portfolio.apps.PortfolioConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'portfolio.middleware.SimpleCORSMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR, BASE_DIR / 'admin_panel'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'backend.wsgi.application'
ASGI_APPLICATION = 'backend.asgi.application'

# Database:
# 1. PostgreSQL whenever DATABASE_URL / SUPABASE_DB_URL / POSTGRES_URL / POSTGRES_PRISMA_URL is set
# 2. Local BASE_DIR/db.sqlite3 for localhost development
# 3. Read-only fallback /tmp/portfolio.sqlite3 on Vercel ONLY when no external DB is linked yet
#    (production write endpoints refuse ephemeral storage until DATABASE_URL is configured).
DATABASE_URL = (
    os.environ.get('DATABASE_URL', '').strip().strip('"').strip("'")
    or os.environ.get('SUPABASE_DB_URL', '').strip().strip('"').strip("'")
    or os.environ.get('POSTGRES_URL', '').strip().strip('"').strip("'")
    or os.environ.get('POSTGRES_PRISMA_URL', '').strip().strip('"').strip("'")
    or os.environ.get('POSTGRES_URL_NON_POOLING', '').strip().strip('"').strip("'")
)

# Valid libpq / psycopg2 connection options (strips Supabase/Prisma params like pgbouncer, supa, connection_limit)
_ALLOWED_LIBPQ_OPTIONS = {
    'sslmode',
    'sslrootcert',
    'sslcert',
    'sslkey',
    'connect_timeout',
    'application_name',
    'keepalives',
    'keepalives_idle',
    'keepalives_interval',
    'keepalives_count',
    'target_session_attrs',
    'options',
}

def _normalize_database_url(raw_url: str) -> tuple[str, str]:
    """
    Normalizes a PostgreSQL DATABASE_URL safely before parsing:
      - Strips surrounding quotes/whitespace and accidental 'DATABASE_URL=' or 'psql ' prefixes
      - Detects literal '[YOUR-PASSWORD]' placeholder
      - Percent-encodes unescaped special characters (@, #, ?, :, /, [, ], %) in the password
        using rsplit('@', 1) so passwords containing '@' or '#' never trigger ParseError.
    Returns (normalized_url, error_message_without_secrets).
    """
    import urllib.parse

    cleaned = (raw_url or '').strip().strip('"').strip("'")
    if not cleaned:
        return '', ''

    # Strip accidental copy-paste prefixes like "DATABASE_URL=..." or "psql '...'"
    for prefix in ('DATABASE_URL=', 'SUPABASE_DB_URL=', 'POSTGRES_URL=', 'POSTGRES_PRISMA_URL='):
        if cleaned.upper().startswith(prefix):
            cleaned = cleaned[len(prefix):].strip().strip('"').strip("'")
    if cleaned.lower().startswith('psql '):
        cleaned = cleaned[5:].strip().strip('"').strip("'")

    if '[your-password]' in cleaned.lower():
        return '', 'DATABASE_URL still contains the literal [YOUR-PASSWORD] placeholder. Replace it with your real Supabase database password.'

    if '://' not in cleaned:
        return '', 'DATABASE_URL is missing a scheme (must start with postgresql:// or postgres://).'

    scheme, rest = cleaned.split('://', 1)
    if scheme.lower() not in ('postgres', 'postgresql', 'postgis'):
        return '', f'DATABASE_URL has unsupported scheme "{scheme}" (expected postgresql:// or postgres://).'

    if '@' not in rest:
        return '', 'DATABASE_URL is missing "@" separating credentials from host.'

    userinfo, host_and_path = rest.rsplit('@', 1)
    if not host_and_path or '/' not in host_and_path:
        # Append default /postgres DB name if omitted
        if '?' in host_and_path:
            h_part, q_part = host_and_path.split('?', 1)
            host_and_path = f'{h_part}/postgres?{q_part}'
        else:
            host_and_path = f'{host_and_path}/postgres'

    if ':' in userinfo:
        user_part, pass_part = userinfo.split(':', 1)
        # Keep already-encoded escapes intact by unquoting once before quoting safely
        safe_user = urllib.parse.quote(urllib.parse.unquote(user_part), safe='.')
        safe_pass = urllib.parse.quote(urllib.parse.unquote(pass_part), safe='')
        safe_userinfo = f'{safe_user}:{safe_pass}'
    else:
        safe_userinfo = urllib.parse.quote(urllib.parse.unquote(userinfo), safe='.')

    return f'{scheme.lower()}://{safe_userinfo}@{host_and_path}', ''


IS_EPHEMERAL_DB = False
DATABASE_CONFIG_ERROR = ''
if DATABASE_URL:
    _norm_url, _norm_err = _normalize_database_url(DATABASE_URL)
    if _norm_err:
        DATABASE_CONFIG_ERROR = _norm_err
        IS_EPHEMERAL_DB = True
        DATABASES = {
            'default': {
                'ENGINE': 'django.db.backends.sqlite3',
                'NAME': Path('/tmp/portfolio.sqlite3') if IS_VERCEL else (BASE_DIR / 'db.sqlite3'),
            }
        }
    else:
        try:
            _lower_db = _norm_url.lower()
            _is_local_pg = any(h in _lower_db for h in ('@localhost', '@127.0.0.1'))
            _is_supabase_pooler = 'pooler.supabase.com' in _lower_db or ':6543/' in _lower_db
            _ssl_required = (not _is_local_pg) and ('sslmode=disable' not in _lower_db)
            _pg_config = dj_database_url.parse(
                _norm_url,
                conn_max_age=0 if (IS_VERCEL or _is_supabase_pooler) else 60,
                ssl_require=_ssl_required,
            )
            _raw_opts = dict(_pg_config.get('OPTIONS') or {})
            _clean_opts = {k: v for k, v in _raw_opts.items() if k in _ALLOWED_LIBPQ_OPTIONS}
            if _ssl_required:
                _clean_opts.setdefault('sslmode', 'require')
            _clean_opts.setdefault('connect_timeout', 10)
            _pg_config['OPTIONS'] = _clean_opts
            # Required for Supabase PgBouncer transaction pooler (port 6543) & serverless stability
            _pg_config['DISABLE_SERVER_SIDE_CURSORS'] = True
            _pg_config['CONN_HEALTH_CHECKS'] = True
            _pg_config['ATOMIC_REQUESTS'] = False
            DATABASES = {'default': _pg_config}
        except Exception as _db_exc:
            DATABASE_CONFIG_ERROR = f'{type(_db_exc).__name__}: Unable to parse host/port in DATABASE_URL'
            IS_EPHEMERAL_DB = True
            DATABASES = {
                'default': {
                    'ENGINE': 'django.db.backends.sqlite3',
                    'NAME': Path('/tmp/portfolio.sqlite3') if IS_VERCEL else (BASE_DIR / 'db.sqlite3'),
                }
            }
elif IS_VERCEL:
    IS_EPHEMERAL_DB = True
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': Path('/tmp/portfolio.sqlite3'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Kolkata'
USE_I18N = True
USE_TZ = True

# Static & Media Files
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = Path('/tmp/media') if IS_VERCEL else (BASE_DIR / 'media')

BLOB_READ_WRITE_TOKEN = os.environ.get('BLOB_READ_WRITE_TOKEN', '').strip()

# Supabase Integration (PostgreSQL via DATABASE_URL + Supabase Storage for permanent media)
SUPABASE_URL = (
    os.environ.get('SUPABASE_URL', '').strip()
    or os.environ.get('NEXT_PUBLIC_SUPABASE_URL', '').strip()
).rstrip('/')
SUPABASE_PUBLISHABLE_KEY = (
    os.environ.get('SUPABASE_PUBLISHABLE_KEY', '').strip()
    or os.environ.get('NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY', '').strip()
)
SUPABASE_SECRET_KEY = (
    os.environ.get('SUPABASE_SECRET_KEY', '').strip()
    or os.environ.get('SUPABASE_SERVICE_ROLE_KEY', '').strip()
)
SUPABASE_STORAGE_BUCKET = os.environ.get('SUPABASE_STORAGE_BUCKET', 'portfolio-media').strip() or 'portfolio-media'

HAS_SUPABASE_STORAGE = bool(SUPABASE_URL and SUPABASE_SECRET_KEY)
HAS_BLOB_STORAGE = bool(BLOB_READ_WRITE_TOKEN)
HAS_PERSISTENT_MEDIA = HAS_SUPABASE_STORAGE or HAS_BLOB_STORAGE
MEDIA_STORAGE_PROVIDER = (
    'supabase_storage'
    if HAS_SUPABASE_STORAGE
    else ('vercel_blob' if HAS_BLOB_STORAGE else 'local')
)

MAX_UPLOAD_SIZE_MB = max(1, min(int(os.environ.get('MAX_UPLOAD_SIZE_MB', '50')), 100))
MAX_UPLOAD_SIZE_BYTES = MAX_UPLOAD_SIZE_MB * 1024 * 1024
MAX_BLOB_UPLOAD_MB = max(1, min(int(os.environ.get('MAX_BLOB_UPLOAD_MB', '50')), 100))
MAX_BLOB_UPLOAD_BYTES = MAX_BLOB_UPLOAD_MB * 1024 * 1024
FORCE_VERCEL_BLOB_CLIENT_UPLOAD = env_bool('FORCE_VERCEL_BLOB_CLIENT_UPLOAD', default=False)
DATA_UPLOAD_MAX_MEMORY_SIZE = max(MAX_UPLOAD_SIZE_BYTES, MAX_BLOB_UPLOAD_BYTES) * 2
FILE_UPLOAD_MAX_MEMORY_SIZE = max(MAX_UPLOAD_SIZE_BYTES, MAX_BLOB_UPLOAD_BYTES)

ADMIN_SESSION_COOKIE_NAME = 'ajmal_admin_session'
ADMIN_SESSION_HOURS = int(os.environ.get('ADMIN_SESSION_HOURS', '24'))

# Optional Google Integrations (configure real values via environment variables)
SITE_CANONICAL_URL = os.environ.get('SITE_CANONICAL_URL', 'https://ajmalkattichira.in').strip().rstrip('/')
GOOGLE_SITE_VERIFICATION = os.environ.get('GOOGLE_SITE_VERIFICATION', '').strip()
GA4_MEASUREMENT_ID = os.environ.get('GA4_MEASUREMENT_ID', '').strip()

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'portfolio.auth.AdminSessionAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.AllowAny',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.MultiPartParser',
        'rest_framework.parsers.FormParser',
    ],
}

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
