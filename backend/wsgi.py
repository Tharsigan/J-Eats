"""WSGI entry point for production servers:

    gunicorn -c gunicorn.conf.py wsgi:app

Kept apart from app.py so importing app.py (tests, background.py, mailer.py)
never builds an app with the default settings.
"""
from app import create_app

app = create_app()
