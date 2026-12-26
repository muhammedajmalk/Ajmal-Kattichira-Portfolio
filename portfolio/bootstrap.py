"""
Idempotent serverless cold-start bootstrap for Vercel + Supabase PostgreSQL (PgBouncer port 6543).

Key guarantees:
  1. Never masks the original SQL exception behind "current transaction is aborted".
  2. Always rolls back failed transactions and closes stale/broken connections before retrying
     or executing subsequent queries.
  3. Fully compatible with Supabase Transaction Pooler (port 6543) and Session Pooler (port 5432).
  4. Handles both fresh databases AND pre-existing Supabase SQL-initialized tables cleanly
     without deleting or modifying existing user data.
  5. Never exposes database credentials or connection strings in errors/logs.
"""
import os
import re
import threading

from django.conf import settings
from django.core.management import call_command
from django.db import close_old_connections, connection
from django.utils.text import slugify

_BOOTSTRAPPED = False
_BOOTSTRAP_ERROR: dict | None = None
_LOCK = threading.Lock()

REQUIRED_PORTFOLIO_TABLES = {
    'portfolio_admin',
    'portfolio_admin_session',
    'portfolio_website_project',
    'portfolio_graphic_design',
    'portfolio_graphic_design_image',
    'portfolio_site_settings',
    'portfolio_activity_log',
    'portfolio_contact_inquiry',
}


def sanitize_db_error_message(exc: Exception) -> str:
    """Strips any credentials or connection URIs from exception text before logging/reporting."""
    msg = str(exc or '')
    msg = re.sub(r'postgres(?:ql)?://[^\s"\']+', 'postgresql://[REDACTED]', msg, flags=re.IGNORECASE)
    msg = re.sub(r'password\s*=\s*[^\s,;]+', 'password=[REDACTED]', msg, flags=re.IGNORECASE)
    return msg.strip()[:400]


def classify_db_hint(exc: Exception) -> str:
    low = str(exc or '').lower()
    if 'network is unreachable' in low or 'cannot assign requested address' in low or 'no route to host' in low:
        return (
            'Supabase Direct connection (db.<ref>.supabase.co:5432) is IPv6-only and unreachable from Vercel. '
            'Use the Supabase IPv4 Pooler URI (aws-*-*.pooler.supabase.com:6543 or :5432).'
        )
    if 'password authentication failed' in low:
        return 'PostgreSQL password authentication failed. Verify the database password in DATABASE_URL (without [ ] brackets).'
    if 'tenant or user not found' in low:
        return 'Supabase pooler username must include the project reference: postgres.<project-ref>.'
    if 'invalid connection option' in low:
        return 'Unsupported PostgreSQL URI query option detected.'
    if 'pending trigger events' in low:
        return 'PostgreSQL DDL and DML ran inside one atomic migration; ensure atomic=False on data+schema migrations.'
    if 'current transaction is aborted' in low:
        return 'A previous SQL statement failed inside a transaction block and was not rolled back before running the next query.'
    if 'connection already closed' in low:
        return 'Database connection was closed or dropped by the pooler; reset and reconnect cleanly.'
    if 'timeout' in low or 'could not connect' in low:
        return 'Timed out connecting to PostgreSQL. Verify DATABASE_URL host, port (6543/5432), and sslmode=require.'
    return ''


def _format_exception(exc: Exception, stage: str = '') -> dict:
    # Unwrap chained __cause__ / __context__ when present so original DB error is always visible
    root = exc.__cause__ or exc
    return {
        'stage': stage or 'bootstrap',
        'error_type': type(exc).__name__,
        'root_error_type': type(root).__name__,
        'detail': sanitize_db_error_message(exc),
        'root_detail': sanitize_db_error_message(root) if root is not exc else None,
        'hint': classify_db_hint(root) or classify_db_hint(exc),
    }


def reset_db_connection(force_close: bool = False) -> None:
    """
    Safely clears any aborted transaction state and closes stale/unusable connections so
    the next Django query opens a clean fresh PostgreSQL connection (critical for PgBouncer).
    """
    try:
        if connection.connection is not None:
            needs_reset = force_close or connection.needs_rollback or connection.in_atomic_block
            if not needs_reset:
                try:
                    if not connection.is_usable():
                        needs_reset = True
                except Exception:
                    needs_reset = True

            if needs_reset:
                try:
                    connection.rollback()
                except Exception:
                    pass
                try:
                    connection.set_rollback(False)
                except Exception:
                    pass
                try:
                    connection.close()
                except Exception:
                    pass
    except Exception:
        try:
            connection.close()
        except Exception:
            pass
    finally:
        try:
            close_old_connections()
        except Exception:
            pass


def _ensure_postgres_all_tables_and_columns_idempotent() -> None:
    """
    Idempotently guarantees ALL 8 required portfolio tables, SEO columns, indexes, and
    unique poster slugs exist in PostgreSQL. Uses CREATE TABLE IF NOT EXISTS / ADD COLUMN
    IF NOT EXISTS in clean autocommit statements on a fresh connection — NEVER drops or
    deletes existing rows.
    """
    if connection.vendor != 'postgresql':
        return

    reset_db_connection(force_close=True)

    ddl_statements = [
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_admin (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          username varchar(80) NOT NULL UNIQUE,
          email varchar(254) NOT NULL DEFAULT '',
          full_name varchar(120) NOT NULL DEFAULT 'Administrator',
          password_hash varchar(255) NOT NULL,
          is_active boolean NOT NULL DEFAULT true,
          last_login timestamptz NULL,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_admin_session (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          admin_id bigint NOT NULL REFERENCES public.portfolio_admin(id) ON DELETE CASCADE,
          token varchar(128) NOT NULL UNIQUE,
          ip_address inet NULL,
          user_agent varchar(300) NOT NULL DEFAULT '',
          expires_at timestamptz NOT NULL,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_website_project (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          title varchar(200) NOT NULL,
          description text NOT NULL,
          technologies jsonb NOT NULL DEFAULT '[]'::jsonb,
          features jsonb NOT NULL DEFAULT '[]'::jsonb,
          thumbnail varchar(500) NOT NULL DEFAULT '',
          live_url varchar(500) NOT NULL DEFAULT '',
          github_url varchar(500) NOT NULL DEFAULT '',
          is_published boolean NOT NULL DEFAULT true,
          display_order integer NOT NULL DEFAULT 0,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_graphic_design (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          title varchar(200) NOT NULL DEFAULT 'Poster',
          slug varchar(220) NOT NULL DEFAULT '',
          description text NOT NULL DEFAULT '',
          seo_description text NOT NULL DEFAULT '',
          alt_text varchar(300) NOT NULL DEFAULT '',
          category varchar(100) NOT NULL DEFAULT 'Poster Design',
          cover_image varchar(500) NOT NULL DEFAULT '',
          image_width integer NULL,
          image_height integer NULL,
          is_published boolean NOT NULL DEFAULT true,
          display_order integer NOT NULL DEFAULT 0,
          created_at timestamptz NOT NULL DEFAULT now(),
          updated_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_graphic_design_image (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          design_id bigint NOT NULL REFERENCES public.portfolio_graphic_design(id) ON DELETE CASCADE,
          image_path varchar(500) NOT NULL,
          caption varchar(255) NOT NULL DEFAULT '',
          display_order integer NOT NULL DEFAULT 0,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_site_settings (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          site_name varchar(150) NOT NULL DEFAULT 'Ajmal Kattichira',
          tagline varchar(200) NOT NULL DEFAULT 'Welcome to my official portfolio',
          hero_bio text NOT NULL DEFAULT 'A passionate, self-taught Software Engineer and technology enthusiast. I craft high-performance backend systems, scalable REST APIs, and modern web applications with Python & Django.',
          contact_email varchar(254) NOT NULL DEFAULT 'ajmalkattichira543@gmail.com',
          location varchar(200) NOT NULL DEFAULT 'Nilambur, Malappuram, Kerala, India',
          availability varchar(200) NOT NULL DEFAULT 'Open for Remote & Full-Time Roles',
          github_url varchar(500) NOT NULL DEFAULT 'https://github.com/muhammedajmalk',
          linkedin_url varchar(500) NOT NULL DEFAULT 'https://www.linkedin.com/in/muhammed-ajmal-k-4b5822240/',
          instagram_url varchar(500) NOT NULL DEFAULT 'https://www.instagram.com/ajmal__kattichira/?hl=en',
          google_site_verification varchar(255) NOT NULL DEFAULT '',
          updated_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_activity_log (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          admin_id bigint NULL REFERENCES public.portfolio_admin(id) ON DELETE SET NULL,
          action varchar(50) NOT NULL,
          entity_type varchar(50) NOT NULL,
          entity_title varchar(200) NOT NULL,
          details varchar(300) NOT NULL DEFAULT '',
          created_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS public.portfolio_contact_inquiry (
          id bigint GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
          full_name varchar(150) NOT NULL,
          subject varchar(200) NOT NULL,
          contact_number varchar(32) NOT NULL,
          is_read boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT now()
        );
        """,
        """
        ALTER TABLE public.portfolio_graphic_design
          ADD COLUMN IF NOT EXISTS slug varchar(220) NOT NULL DEFAULT '',
          ADD COLUMN IF NOT EXISTS seo_description text NOT NULL DEFAULT '',
          ADD COLUMN IF NOT EXISTS alt_text varchar(300) NOT NULL DEFAULT '',
          ADD COLUMN IF NOT EXISTS image_width integer NULL,
          ADD COLUMN IF NOT EXISTS image_height integer NULL;
        """,
        """
        ALTER TABLE public.portfolio_site_settings
          ADD COLUMN IF NOT EXISTS google_site_verification varchar(255) NOT NULL DEFAULT '';
        """,
        "CREATE INDEX IF NOT EXISTS idx_admin_session_admin_id ON public.portfolio_admin_session (admin_id);",
        "CREATE INDEX IF NOT EXISTS idx_admin_session_expires_at ON public.portfolio_admin_session (expires_at);",
        "CREATE INDEX IF NOT EXISTS idx_website_project_pub_order ON public.portfolio_website_project (is_published, display_order, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_graphic_design_pub_order ON public.portfolio_graphic_design (is_published, display_order, created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_graphic_design_image_design_id ON public.portfolio_graphic_design_image (design_id, display_order);",
        "CREATE INDEX IF NOT EXISTS idx_activity_log_admin_id ON public.portfolio_activity_log (admin_id);",
        "CREATE INDEX IF NOT EXISTS idx_activity_log_created_at ON public.portfolio_activity_log (created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_contact_inquiry_created_at ON public.portfolio_contact_inquiry (created_at DESC);",
        "CREATE INDEX IF NOT EXISTS idx_contact_inquiry_is_read ON public.portfolio_contact_inquiry (is_read);",
    ]

    with connection.cursor() as cursor:
        for stmt in ddl_statements:
            cursor.execute(stmt)

        # Backfill missing slugs & SEO fields for any pre-existing poster rows before creating unique index
        cursor.execute(
            "SELECT id, title, category, description, alt_text, seo_description "
            "FROM public.portfolio_graphic_design WHERE slug = '' ORDER BY id;"
        )
        rows = cursor.fetchall()
        if rows:
            cursor.execute("SELECT slug FROM public.portfolio_graphic_design WHERE slug <> '';")
            used = {r[0] for r in cursor.fetchall()}
            for row_id, title, category, description, alt_text, seo_desc in rows:
                clean_title = (title or '').strip() or 'Graphic Design Poster'
                clean_cat = (category or '').strip() or 'Poster Design'
                base = slugify(clean_title)[:180] or f'poster-{row_id}'
                cand = base
                n = 2
                while cand in used:
                    cand = f'{base[:170]}-{n}'
                    n += 1
                used.add(cand)
                new_alt = (alt_text or '').strip() or (
                    f'{clean_title} — {clean_cat} by Ajmal Kattichira (ZYNEX Advertising, Nilambur)'
                )[:300]
                new_desc = (seo_desc or '').strip() or (description or '').strip() or (
                    f'Explore "{clean_title}", a custom {clean_cat.lower()} created by Ajmal Kattichira '
                    f'(ZYNEX Advertising) in Nilambur, Malappuram, Kerala.'
                )[:320]
                cursor.execute(
                    "UPDATE public.portfolio_graphic_design "
                    "SET slug = %s, alt_text = %s, seo_description = %s WHERE id = %s;",
                    [cand, new_alt, new_desc, row_id],
                )

        cursor.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS portfolio_graphic_design_slug_uniq "
            "ON public.portfolio_graphic_design (slug);"
        )


def _needs_schema_sync() -> bool:
    existing_tables = set(connection.introspection.table_names())
    if not REQUIRED_PORTFOLIO_TABLES.issubset(existing_tables):
        return True
    with connection.cursor() as cursor:
        gfx_cols = {
            col.name
            for col in connection.introspection.get_table_description(cursor, 'portfolio_graphic_design')
        }
        site_cols = {
            col.name
            for col in connection.introspection.get_table_description(cursor, 'portfolio_site_settings')
        }
    if not {'slug', 'seo_description', 'alt_text', 'image_width', 'image_height'}.issubset(gfx_cols):
        return True
    if 'google_site_verification' not in site_cols:
        return True
    return False


def get_bootstrap_error() -> dict | None:
    return _BOOTSTRAP_ERROR


def ensure_serverless_ready(raise_on_error: bool = False) -> bool:
    global _BOOTSTRAPPED, _BOOTSTRAP_ERROR
    if _BOOTSTRAPPED:
        return True

    with _LOCK:
        if _BOOTSTRAPPED:
            return True

        original_migration_error: dict | None = None

        try:
            # 1. Start from a clean, healthy connection
            reset_db_connection(force_close=False)
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1;')
                cursor.fetchone()

            # 2. Synchronize schema safely without ever hiding the original SQL error
            if _needs_schema_sync():
                if connection.vendor == 'postgresql':
                    # On PostgreSQL (including Supabase PgBouncer Transaction Pooler port 6543),
                    # idempotent DDL guarantees all 8 tables & SEO columns exist whether the DB
                    # is brand new OR pre-initialized via Supabase SQL Editor (zero DuplicateTable crashes).
                    _ensure_postgres_all_tables_and_columns_idempotent()
                    reset_db_connection(force_close=True)
                    try:
                        call_command('migrate', '--fake-initial', '--noinput', verbosity=0)
                    except Exception as mig_exc:
                        original_migration_error = _format_exception(mig_exc, stage='django_migrate')
                        # CRITICAL: Roll back & close the aborted transaction BEFORE running any follow-up command!
                        reset_db_connection(force_close=True)
                        try:
                            call_command('migrate', 'portfolio', '--fake', '--noinput', verbosity=0)
                        except Exception:
                            reset_db_connection(force_close=True)
                else:
                    try:
                        call_command('migrate', '--fake-initial', '--noinput', verbosity=0)
                    except Exception as mig_exc:
                        original_migration_error = _format_exception(mig_exc, stage='django_migrate')
                        reset_db_connection(force_close=True)
                        raise

                # Final verification that every required table and SEO column is actually present
                reset_db_connection(force_close=False)
                if _needs_schema_sync():
                    raise RuntimeError(
                        'Schema synchronization completed, but required portfolio tables or SEO columns are still missing.'
                    )

            # 3. Seed initial portfolio content only if both project tables are empty (never overwrites existing data)
            from portfolio.models import Admin, GraphicDesign, SiteSettings, WebsiteProject

            SiteSettings.get_solo()
            if not WebsiteProject.objects.exists() and not GraphicDesign.objects.exists():
                call_command('seed_portfolio', verbosity=0)

            # 4. Auto-provision or sync admin account only if env vars are explicitly provided
            init_user = os.environ.get('ADMIN_INIT_USERNAME', '').strip()
            init_pass = os.environ.get('ADMIN_INIT_PASSWORD', '')
            if init_user and len(init_pass) >= 8:
                existing_admin = Admin.objects.filter(username__iexact=init_user).first()
                if not existing_admin or not existing_admin.check_password(init_pass):
                    call_command('create_admin', '--non-interactive', verbosity=0)

            _BOOTSTRAP_ERROR = None
            _BOOTSTRAPPED = True
            return True
        except Exception as exc:
            # CRITICAL: Always roll back and close broken/aborted connections so the HTTP handler
            # gets a clean fresh connection instead of "current transaction is aborted" / "connection already closed"!
            reset_db_connection(force_close=True)
            err_info = _format_exception(exc, stage='bootstrap')
            if original_migration_error:
                err_info['original_migration_error'] = original_migration_error
            _BOOTSTRAP_ERROR = err_info
            if raise_on_error:
                raise
            return False
        finally:
            # On Vercel/PgBouncer, close the bootstrap connection cleanly so each WSGI request starts fresh
            if getattr(settings, 'IS_VERCEL', False):
                reset_db_connection(force_close=True)


# Backward-compatible private aliases used by views/tests
_sanitize_error_message = sanitize_db_error_message
_classify_db_hint = classify_db_hint
