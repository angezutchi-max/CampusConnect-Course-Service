"""
Django settings for course_project (CampusConnect - Service des cours).
Microservice: course-service
Auteur: Lauren (Membre 4)
Base de données isolée: course_db
"""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def _environment_list(name):
    return [
        value.strip()
        for value in os.environ.get(name, '').split(',')
        if value.strip()
    ]


DEBUG = os.environ.get('DJANGO_DEBUG', 'True').lower() == 'true'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '')
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured(
            'DJANGO_SECRET_KEY must be configured when DJANGO_DEBUG=False.'
        )
    SECRET_KEY = 'local-development-only-course-service-key'

COURSE_DEV_ROLE_HEADERS = os.environ.get(
    'COURSE_DEV_ROLE_HEADERS',
    'True' if DEBUG else 'False',
).lower() == 'true'
GATEWAY_SHARED_SECRET = os.environ.get('GATEWAY_SHARED_SECRET', '')
if GATEWAY_SHARED_SECRET and len(GATEWAY_SHARED_SECRET.encode('utf-8')) < 32:
    raise ValueError('GATEWAY_SHARED_SECRET must be at least 32 UTF-8 bytes.')

if DEBUG:
    ALLOWED_HOSTS = ['*']
else:
    ALLOWED_HOSTS = list(dict.fromkeys(
        _environment_list('DJANGO_ALLOWED_HOSTS')
        + [os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()]
        + ['localhost', '127.0.0.1']
    ))
    ALLOWED_HOSTS = [host for host in ALLOWED_HOSTS if host]

CSRF_TRUSTED_ORIGINS = _environment_list('CSRF_TRUSTED_ORIGINS')
render_hostname = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if render_hostname:
    CSRF_TRUSTED_ORIGINS.append(f'https://{render_hostname}')
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party apps
    'rest_framework',
    'corsheaders',
    # Domain microservice app
    'course_app',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'course_app.middleware.ApiResponseLoggingMiddleware',
]

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'course_api': {
            'format': '%(asctime)s %(levelname)s %(message)s',
        },
    },
    'handlers': {
        'course_api_console': {
            'class': 'logging.StreamHandler',
            'formatter': 'course_api',
        },
    },
    'loggers': {
        'course_app.api': {
            'handlers': ['course_api_console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

ROOT_URLCONF = 'course_project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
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

WSGI_APPLICATION = 'course_project.wsgi.application'

# =========================================================================
# Base de données isolée : course_db (Étape 1 du cahier des charges)
# =========================================================================
DATABASE_URL = os.environ.get('DATABASE_URL', '').strip()
if DATABASE_URL:
    import dj_database_url

    DATABASES = {
        'default': dj_database_url.parse(
            DATABASE_URL,
            conn_max_age=600,
        ),
    }
elif not DEBUG:
    raise ImproperlyConfigured(
        'DATABASE_URL must be configured when DJANGO_DEBUG=False.'
    )
else:
    COURSE_DB_NAME = os.environ.get('COURSE_DB_NAME', 'course_db.sqlite3')
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / COURSE_DB_NAME,
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

LANGUAGE_CODE = 'fr-fr'
TIME_ZONE = 'Africa/Douala'
USE_I18N = True
USE_L10N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
if not DEBUG:
    STATICFILES_STORAGE = (
        'whitenoise.storage.CompressedManifestStaticFilesStorage'
    )
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True

# =========================================================================
# CORS Configuration (Connexion front-end React Native & Web)
# =========================================================================
CORS_ALLOW_ALL_ORIGINS = DEBUG
CORS_ALLOWED_ORIGINS = _environment_list('CORS_ALLOWED_ORIGINS')
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_METHODS = [
    'DELETE',
    'GET',
    'OPTIONS',
    'PATCH',
    'POST',
    'PUT',
]
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'x-client-platform',
    'x-course-role',
    'x-course-user-id',
]

# =========================================================================
# Django REST Framework Configuration
# =========================================================================
REST_FRAMEWORK = {
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ],
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.FormParser',
        'rest_framework.parsers.MultiPartParser',
    ],
    'UNAUTHENTICATED_USER': None,
}

# =========================================================================
# Service Discovery & Gateway Configuration
# =========================================================================
EUREKA_SERVER_URL = os.environ.get(
    'EUREKA_SERVER_URL',
    'http://192.168.253.183:8761/eureka/',
)
SERVICE_PORT = int(os.environ.get('COURSE_SERVICE_PORT', 8000))
SERVICE_NAME = 'COURSE-SERVICE'
API_GATEWAY_URL = os.environ.get(
    'API_GATEWAY_URL',
    'http://10.123.36.183:8080' if DEBUG else '',
).rstrip('/')
LECTURER_SERVICE_URL = os.environ.get(
    'LECTURER_SERVICE_URL',
    'http://192.168.253.183:8085/api/lecturers' if DEBUG else '',
)
LECTURER_SERVICE_AUTH_USER_ID = os.environ.get(
    'LECTURER_SERVICE_AUTH_USER_ID',
    'auth-user-03',
)
STUDENT_SERVICE_URL = os.environ.get(
    'STUDENT_SERVICE_URL',
    f'{API_GATEWAY_URL}/api/students' if DEBUG and API_GATEWAY_URL else '',
)
ENROLLMENT_SERVICE_URL = os.environ.get(
    'ENROLLMENT_SERVICE_URL',
    'http://localhost:8002/api/enrollments' if DEBUG else '',
)
STUDENT_SERVICE_AUTH_TOKEN = os.environ.get('STUDENT_SERVICE_AUTH_TOKEN', '')
STUDENT_SERVICE_TIMEOUT = float(os.environ.get('STUDENT_SERVICE_TIMEOUT', 2.5))
COURSE_EUREKA_ENABLED = os.environ.get(
    'COURSE_EUREKA_ENABLED',
    'True' if DEBUG else 'False',
).lower() == 'true'
COURSE_EUREKA_RENEWAL_INTERVAL = int(os.environ.get('COURSE_EUREKA_RENEWAL_INTERVAL', 30))
COURSE_SERVICE_IP = os.environ.get('COURSE_SERVICE_IP', '192.168.253.186')
RABBITMQ_URL = os.environ.get(
    'RABBITMQ_URL',
    'amqp://guest:guest@localhost:5672/%2F',
)
RABBITMQ_SOCKET_TIMEOUT = float(os.environ.get('RABBITMQ_SOCKET_TIMEOUT', 3))
