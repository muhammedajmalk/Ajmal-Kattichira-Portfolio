"""
Idempotent serverless cold-start bootstrap for Vercel deployments.
Ensures migrations, initial portfolio seed data, and env-configured admin exist
without ever blocking warm requests or overwriting existing records.
"""
import os
import threading

from django.core.management import call_command
from django.db import connection

_BOOTSTRAPPED = False
_LOCK = threading.Lock()


def ensure_serverless_ready() -> None:
    global _BOOTSTRAPPED
    if _BOOTSTRAPPED:
        return

    with _LOCK:
        if _BOOTSTRAPPED:
            return

        # 1. Run migrations if any core portfolio table or SEO column is not present yet
        existing_tables = set(connection.introspection.table_names())
        required_tables = {'portfolio_admin', 'portfolio_website_project', 'portfolio_graphic_design', 'portfolio_contact_inquiry'}
        needs_migrate = not required_tables.issubset(existing_tables)
        if not needs_migrate:
            try:
                with connection.cursor() as cursor:
                    gfx_cols = {
                        col.name
                        for col in connection.introspection.get_table_description(cursor, 'portfolio_graphic_design')
                    }
                    site_cols = {
                        col.name
                        for col in connection.introspection.get_table_description(cursor, 'portfolio_site_settings')
                    }
                if not {'slug', 'seo_description', 'alt_text'}.issubset(gfx_cols) or 'google_site_verification' not in site_cols:
                    needs_migrate = True
            except Exception:
                needs_migrate = True

        if needs_migrate:
            call_command('migrate', '--noinput', verbosity=0)

        # 2. Seed initial portfolio content only if both project tables are empty
        from portfolio.models import Admin, GraphicDesign, SiteSettings, WebsiteProject

        SiteSettings.get_solo()
        if not WebsiteProject.objects.exists() and not GraphicDesign.objects.exists():
            call_command('seed_portfolio', verbosity=0)

        # 3. Auto-provision or sync admin account if env vars are provided
        init_user = os.environ.get('ADMIN_INIT_USERNAME', '').strip()
        init_pass = os.environ.get('ADMIN_INIT_PASSWORD', '')
        if init_user and len(init_pass) >= 8:
            existing_admin = Admin.objects.filter(username__iexact=init_user).first()
            if not existing_admin or not existing_admin.check_password(init_pass):
                call_command('create_admin', '--non-interactive', verbosity=0)

        _BOOTSTRAPPED = True
