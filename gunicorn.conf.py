"""Конфигурационный файл Gunicorn для запуска Django-приложения (app.wsgi)."""

import os

wsgi_app = 'app.wsgi:application'
bind = os.environ.get('GUNICORN_BIND', '0.0.0.0:8000')
workers = int(os.environ.get('GUNICORN_WORKERS', '2'))
worker_class = 'sync'
# Автоматическая перезагрузка воркеров при изменении .py файлов в примонтированной директории
reload = os.environ.get('GUNICORN_RELOAD', 'True').lower() in {'1', 'true', 'yes', 'on'}
timeout = 30
keepalive = 5
accesslog = os.environ.get('GUNICORN_ACCESS_LOG', '-')
errorlog = '-'
loglevel = os.environ.get('GUNICORN_LOG_LEVEL', 'info')
