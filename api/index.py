"""
Vercel Python Serverless WSGI entrypoint for Ajmal Kattichira Portfolio Backend.
Handles /api/*, /admin, /admin/*, /admin-assets/*, /media/*, /posters/*, /sitemap.xml, and /django-admin/*.
"""
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'backend.settings')

from django.core.wsgi import get_wsgi_application  # noqa: E402

django_app = get_wsgi_application()

from portfolio.bootstrap import ensure_serverless_ready  # noqa: E402


def application(environ, start_response):
    # Non-fatal cold-start bootstrap so /api/health/ can report exact DB diagnostics cleanly
    ensure_serverless_ready(raise_on_error=False)
    return django_app(environ, start_response)


# Vercel Python runtime looks for `app` or `application`
app = application
