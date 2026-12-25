"""
Настройки проекта «ИС планирования и сопровождения хирургических операций».

Конфигурация загружается из переменных окружения / .env-файла:
- локально читается .env.local;
- в docker-compose переменные приходят из .env.docker (env_file).
Путь к файлу можно переопределить переменной ENV_FILE.
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env():
    if load_dotenv is None:
        return
    explicit = os.environ.get('ENV_FILE')
    env_path = BASE_DIR / (explicit or '.env.local')
    if env_path.exists():
        load_dotenv(env_path, override=False)


_load_env()


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if isinstance(value, str):
        value = value.strip()
    if required and not value:
        raise ImproperlyConfigured(f'Задайте переменную окружения {name} (см. .env.example)')
    return value


def env_bool(name, default='False'):
    return str(env(name, default)).lower() in {'1', 'true', 'yes', 'on'}


def env_list(name, default=''):
    return [item.strip() for item in str(env(name, default)).split(',') if item.strip()]


SECRET_KEY = env('SECRET_KEY', 'dev-surgical-mis-secret-key')
DEBUG = env_bool('DEBUG', 'True')
ALLOWED_HOSTS = env_list('ALLOWED_HOSTS', 'localhost,127.0.0.1,0.0.0.0,mis,testserver')
SITE_BASE_URL = env('SITE_BASE_URL', 'http://localhost:8080')
CSRF_TRUSTED_ORIGINS = [
    'http://localhost',
    'http://localhost:8000',
    'http://localhost:8002',
    'http://localhost:8080',
    'http://127.0.0.1',
    'http://127.0.0.1:8000',
    'http://127.0.0.1:8002',
    'http://127.0.0.1:8080',
]

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'surgery.apps.SurgeryConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'surgery.middleware.MisAuthMiddleware',
]

ROOT_URLCONF = 'app.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.template.context_processors.media',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'surgery.context_processors.mis_navigation',
            ],
        },
    },
]

WSGI_APPLICATION = 'app.wsgi.application'
ASGI_APPLICATION = 'app.asgi.application'

# ---------- База данных: PostgreSQL (или SQLite при DB_ENGINE=sqlite) ----------

DB_ENGINE = env('DB_ENGINE', 'postgresql').lower()

if DB_ENGINE == 'sqlite':
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / env('SQLITE_PATH', 'db.sqlite3'),
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': env('DB_NAME', 'surgery_mis'),
            'USER': env('DB_USER', 'surgery_mis'),
            'PASSWORD': env('DB_PASSWORD', 'surgery_mis_password'),
            'HOST': env('DB_HOST', 'localhost'),
            'PORT': env('DB_PORT', '5432'),
            'CONN_MAX_AGE': int(env('DB_CONN_MAX_AGE', '60')),
        }
    }

# ---------- Локализация ----------

LANGUAGE_CODE = 'ru-ru'
TIME_ZONE = 'Europe/Moscow'
USE_I18N = True
USE_TZ = True

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
]

LOGIN_URL = '/login/'
LOGIN_REDIRECT_URL = '/'

# ---------- Статика и медиа ----------

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'static'
SERVE_STATIC = env_bool('SERVE_STATIC', 'True')

MEDIA_URL = '/uploads/'
MEDIA_ROOT = BASE_DIR / 'uploads'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
