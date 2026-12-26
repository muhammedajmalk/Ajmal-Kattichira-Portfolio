import mimetypes
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.html import escape as html_escape
from PIL import Image
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .auth import IsPortfolioAdmin, extract_session_token
from .bootstrap import (
    REQUIRED_PORTFOLIO_TABLES,
    classify_db_hint,
    get_bootstrap_error,
    reset_db_connection,
    sanitize_db_error_message,
)
from .models import (
    ActivityLog,
    Admin,
    AdminSession,
    ContactInquiry,
    GraphicDesign,
    GraphicDesignImage,
    SiteSettings,
    WebsiteProject,
)
from .serializers import (
    ActivityLogSerializer,
    AdminSerializer,
    ContactInquirySerializer,
    GraphicDesignImageSerializer,
    GraphicDesignSerializer,
    SiteSettingsSerializer,
    WebsiteProjectSerializer,
)
from .seo import get_active_google_verification, humanize_filename
from .seo_pages import (
    build_dynamic_sitemap_xml,
    render_poster_detail_html,
    render_poster_gallery_html,
)
from .validators import (
    ALLOWED_EXTENSIONS,
    ALLOWED_MIME_TYPES,
    UPLOAD_FOLDERS,
    create_upload_grant_token,
    delete_uploaded_image,
    generate_vercel_blob_client_token,
    is_cloud_media_url,
    list_supabase_storage_files,
    list_uploaded_blobs,
    save_uploaded_image,
    validate_blob_upload_pathname,
    validate_registered_blob_url,
    verify_upload_grant_token,
)


def is_admin_request(request) -> bool:
    return isinstance(request.user, Admin) and request.user.is_active


def log_activity(admin, action: str, entity_type: str, entity_title: str, details: str = '') -> None:
    ActivityLog.objects.create(
        admin=admin if isinstance(admin, Admin) else None,
        action=action,
        entity_type=entity_type,
        entity_title=entity_title[:200],
        details=details[:300],
    )


def parse_bool_field(value, default: bool = True) -> bool:
    if value is None or value == '':
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


class PermanentDatabaseRequiredError(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = (
        'Permanent PostgreSQL database (DATABASE_URL) is not configured on this deployment. '
        'Refusing to write to temporary serverless storage.'
    )
    default_code = 'permanent_database_required'


def require_persistent_database_in_production() -> None:
    """
    Blocks write operations on Vercel when DATABASE_URL is missing (ephemeral /tmp SQLite),
    so production data is never silently written to temporary storage.
    """
    if getattr(settings, 'IS_VERCEL', False) and getattr(settings, 'IS_EPHEMERAL_DB', False):
        raise PermanentDatabaseRequiredError()


def parse_int_field(value, default: int = 0) -> int:
    if value is None or value == '':
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# =============================================================================
# STATIC & SPA PAGE VIEWS (Preserves existing frontend + serves /admin)
# =============================================================================

def serve_file_from_base(relative_path: str):
    base = Path(settings.BASE_DIR).resolve()
    target = (base / relative_path).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        raise Http404('Invalid path')
    if not target.is_file():
        raise Http404('File not found')
    content_type, _ = mimetypes.guess_type(str(target))
    if target.suffix == '.webmanifest':
        content_type = 'application/manifest+json; charset=utf-8'
    elif target.suffix == '.ico':
        content_type = 'image/vnd.microsoft.icon'
    elif target.suffix == '.svg':
        content_type = 'image/svg+xml'
    return FileResponse(open(target, 'rb'), content_type=content_type or 'application/octet-stream')


def _serve_html_with_google_tags(relative_path: str):
    base = Path(settings.BASE_DIR).resolve()
    target = (base / relative_path).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        raise Http404('Invalid path')
    if not target.is_file():
        raise Http404('File not found')

    html = target.read_text(encoding='utf-8')
    snippets = []
    gsc = get_active_google_verification()
    if gsc and 'google-site-verification' not in html:
        snippets.append(f'  <meta name="google-site-verification" content="{html_escape(gsc)}">')

    ga4 = getattr(settings, 'GA4_MEASUREMENT_ID', '').strip()
    if ga4 and 'googletagmanager.com/gtag/js' not in html:
        safe_ga4 = html_escape(ga4)
        snippets.append(
            f'  <script async src="https://www.googletagmanager.com/gtag/js?id={safe_ga4}"></script>\n'
            f'  <script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}'
            f'gtag("js",new Date());gtag("config","{safe_ga4}");</script>'
        )

    if snippets and '</head>' in html:
        html = html.replace('</head>', '\n'.join(snippets) + '\n</head>', 1)

    return HttpResponse(html, content_type='text/html; charset=utf-8')


def portfolio_home_view(request):
    return _serve_html_with_google_tags('index.html')


ALLOWED_SERVICE_SLUGS = {
    'website-development',
    'graphic-design',
    'social-media-design',
    'ecommerce-development',
}


def service_page_view(request, slug: str):
    clean = (slug or '').strip('/').lower()
    if clean not in ALLOWED_SERVICE_SLUGS:
        raise Http404('Service page not found')
    return _serve_html_with_google_tags(f'services/{clean}/index.html')


def dynamic_sitemap_view(request):
    """Automatically generated XML + Google Image Sitemap synced with live DB content."""
    xml_body = build_dynamic_sitemap_xml()
    response = HttpResponse(xml_body, content_type='application/xml; charset=utf-8')
    response['Cache-Control'] = 'public, max-age=300, s-maxage=300, stale-while-revalidate=600'
    return response


def poster_gallery_page_view(request):
    """Server-rendered, Google-crawlable Graphic Design Poster Gallery at /posters/."""
    posters = list(
        GraphicDesign.objects.filter(is_published=True).prefetch_related('gallery_images')
    )
    html = render_poster_gallery_html(posters)
    response = HttpResponse(html, content_type='text/html; charset=utf-8')
    response['Cache-Control'] = 'public, max-age=120, s-maxage=300, stale-while-revalidate=600'
    return response


def poster_detail_page_view(request, slug: str):
    """Server-rendered SEO & Google Images page for an individual published poster."""
    poster = get_object_or_404(
        GraphicDesign.objects.prefetch_related('gallery_images'),
        slug=slug,
        is_published=True,
    )
    related = list(
        GraphicDesign.objects.filter(is_published=True)
        .exclude(pk=poster.pk)
        .order_by('display_order', '-created_at')[:6]
    )
    html = render_poster_detail_html(poster, related)
    response = HttpResponse(html, content_type='text/html; charset=utf-8')
    response['Cache-Control'] = 'public, max-age=120, s-maxage=300, stale-while-revalidate=600'
    return response


def admin_panel_view(request, subpath=''):
    return serve_file_from_base('admin_panel/index.html')


def admin_asset_view(request, filename: str):
    if filename not in ('admin.css', 'admin.js', 'vercel-blob-client.js', 'image-compressor.js'):
        raise Http404('Asset not found')
    return serve_file_from_base(f'admin_panel/{filename}')


def root_static_file_view(request, filename: str):
    allowed_root = {
        'styles.css',
        'main.js',
        'favicon.ico',
        'favicon.svg',
        'og-image.jpg',
        'robots.txt',
        'sitemap.xml',
        'site.webmanifest',
    }
    if filename not in allowed_root:
        raise Http404('File not found')
    return serve_file_from_base(filename)


def portfolio_asset_view(request, filepath: str):
    return serve_file_from_base(f'assets/{filepath}')


def media_file_view(request, filepath: str):
    media_root = Path(settings.MEDIA_ROOT).resolve()
    target = (media_root / filepath).resolve()
    try:
        target.relative_to(media_root)
    except ValueError:
        raise Http404('Invalid media path')
    if not target.is_file():
        raise Http404('Media file not found')
    content_type, _ = mimetypes.guess_type(str(target))
    return FileResponse(open(target, 'rb'), content_type=content_type or 'application/octet-stream')


# =============================================================================
# DATABASE & STORAGE HEALTH CHECK (No secrets exposed)
# =============================================================================

class HealthCheckView(APIView):
    """Verifies live PostgreSQL/database connectivity, required tables, and Blob storage readiness."""

    permission_classes = [AllowAny]

    def get(self, request):
        db_cfg = settings.DATABASES.get('default', {})
        engine = str(db_cfg.get('ENGINE', ''))
        is_postgres = 'postgresql' in engine or 'postgis' in engine
        is_ephemeral = bool(getattr(settings, 'IS_EPHEMERAL_DB', False))
        has_database_url = bool(getattr(settings, 'DATABASE_URL', '').strip())
        db_config_error = str(getattr(settings, 'DATABASE_CONFIG_ERROR', '') or '')
        has_blob = bool(getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip())

        db_connected = False
        db_error = None
        existing_tables: set[str] = set()
        missing_tables: list[str] = sorted(REQUIRED_PORTFOLIO_TABLES)
        seo_columns_ready = False
        counts = {}

        try:
            # Always clear any stale/aborted/closed connection before probing live DB health
            reset_db_connection(force_close=False)
            with connection.cursor() as cursor:
                cursor.execute('SELECT 1;')
                cursor.fetchone()
            db_connected = True
            existing_tables = set(connection.introspection.table_names())
            missing_tables = sorted(REQUIRED_PORTFOLIO_TABLES - existing_tables)
            if 'portfolio_graphic_design' in existing_tables and 'portfolio_site_settings' in existing_tables:
                with connection.cursor() as cursor:
                    gfx_cols = {
                        c.name
                        for c in connection.introspection.get_table_description(cursor, 'portfolio_graphic_design')
                    }
                    site_cols = {
                        c.name
                        for c in connection.introspection.get_table_description(cursor, 'portfolio_site_settings')
                    }
                seo_columns_ready = (
                    {'slug', 'seo_description', 'alt_text', 'image_width', 'image_height'}.issubset(gfx_cols)
                    and 'google_site_verification' in site_cols
                )
            if not missing_tables and seo_columns_ready:
                counts = {
                    'admins': Admin.objects.count(),
                    'website_projects': WebsiteProject.objects.count(),
                    'graphic_designs': GraphicDesign.objects.count(),
                    'contact_inquiries': ContactInquiry.objects.count(),
                }
        except Exception as exc:
            reset_db_connection(force_close=True)
            root = exc.__cause__ or exc
            db_error = {
                'error_type': type(exc).__name__,
                'root_error_type': type(root).__name__,
                'detail': sanitize_db_error_message(exc),
                'root_detail': sanitize_db_error_message(root) if root is not exc else None,
                'hint': classify_db_hint(root) or classify_db_hint(exc),
            }

        bootstrap_error = get_bootstrap_error()
        is_permanent_db = bool(is_postgres and not is_ephemeral and db_connected)
        tables_ready = bool(db_connected and not missing_tables and seo_columns_ready)
        overall_ok = bool(db_connected and tables_ready and (not getattr(settings, 'IS_VERCEL', False) or is_permanent_db))

        return Response(
            {
                'ok': overall_ok,
                'database_url_configured': has_database_url,
                'database_config_error': db_config_error or None,
                'database_engine': 'postgresql' if is_postgres else 'sqlite',
                'database_connected': db_connected,
                'is_permanent_db': is_permanent_db,
                'is_ephemeral_db': is_ephemeral,
                'tables_ready': tables_ready,
                'tables_present': sorted(REQUIRED_PORTFOLIO_TABLES & existing_tables),
                'missing_tables': missing_tables,
                'seo_columns_ready': seo_columns_ready,
                'has_blob_storage': has_blob,
                'counts': counts,
                'bootstrap_error': bootstrap_error,
                'db_error': db_error,
            },
            status=status.HTTP_200_OK if (db_connected and tables_ready) else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


# =============================================================================
# ADMIN AUTHENTICATION & DASHBOARD STATS
# =============================================================================

class AdminLoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        username = str(request.data.get('username', '')).strip()
        password = str(request.data.get('password', ''))

        if not username or not password:
            return Response(
                {'detail': 'Username and password are required.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        admin = Admin.objects.filter(username__iexact=username, is_active=True).first()
        if not admin or not admin.check_password(password):
            return Response(
                {'detail': 'Invalid username or password.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # Clean up expired sessions for this admin
        AdminSession.objects.filter(admin=admin, expires_at__lte=timezone.now()).delete()
        session = AdminSession.create_for_admin(admin, request=request)
        admin.last_login = timezone.now()
        admin.save(update_fields=['last_login'])

        log_activity(admin, 'login', 'auth', admin.username, 'Signed in to Admin Dashboard')

        response = Response(
            {
                'message': 'Login successful.',
                'admin': AdminSerializer(admin).data,
                'token': session.token,
            },
            status=status.HTTP_200_OK,
        )
        cookie_name = getattr(settings, 'ADMIN_SESSION_COOKIE_NAME', 'ajmal_admin_session')
        max_age = getattr(settings, 'ADMIN_SESSION_HOURS', 24) * 3600
        response.set_cookie(
            key=cookie_name,
            value=session.token,
            max_age=max_age,
            httponly=True,
            secure=not settings.DEBUG,
            samesite='Lax',
            path='/',
        )
        return response


class AdminLogoutView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        token = extract_session_token(request)
        if token:
            session = AdminSession.objects.select_related('admin').filter(token=token).first()
            if session:
                log_activity(session.admin, 'logout', 'auth', session.admin.username, 'Signed out')
                session.delete()

        response = Response({'message': 'Logged out successfully.'}, status=status.HTTP_200_OK)
        cookie_name = getattr(settings, 'ADMIN_SESSION_COOKIE_NAME', 'ajmal_admin_session')
        response.delete_cookie(cookie_name, path='/')
        return response


class AdminMeView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def get(self, request):
        return Response({'authenticated': True, 'admin': AdminSerializer(request.user).data})


class AdminStatusView(APIView):
    """Public auth status endpoint for Admin Dashboard boot (no 401 console noise)."""

    permission_classes = [AllowAny]

    def get(self, request):
        has_admin = Admin.objects.exists()
        if is_admin_request(request):
            return Response(
                {
                    'authenticated': True,
                    'setup_required': False,
                    'admin': AdminSerializer(request.user).data,
                }
            )
        return Response(
            {
                'authenticated': False,
                'setup_required': not has_admin,
                'admin': None,
            }
        )


class AdminInitialSetupView(APIView):
    """
    One-time secure admin account creation strictly allowed ONLY when 0 Admin rows exist.
    Immediately returns 403 Forbidden once any admin account exists in the database.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        if Admin.objects.exists():
            return Response(
                {'detail': 'Admin account already configured. Please sign in.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        username = str(request.data.get('username', '')).strip()
        email = str(request.data.get('email', '')).strip()
        full_name = str(request.data.get('full_name', '')).strip() or 'Muhammed Ajmal Kattichira'
        password = str(request.data.get('password', ''))

        if len(username) < 3:
            return Response(
                {'detail': 'Username must be at least 3 characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if len(password) < 8:
            return Response(
                {'detail': 'Password must be at least 8 characters.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        admin = Admin(username=username, email=email, full_name=full_name, is_active=True)
        admin.set_password(password)
        admin.last_login = timezone.now()
        admin.save()

        session = AdminSession.create_for_admin(admin, request=request)
        log_activity(admin, 'created', 'auth', admin.username, 'Initial admin setup completed')

        response = Response(
            {
                'message': 'Admin account created and signed in.',
                'admin': AdminSerializer(admin).data,
                'token': session.token,
            },
            status=status.HTTP_201_CREATED,
        )
        cookie_name = getattr(settings, 'ADMIN_SESSION_COOKIE_NAME', 'ajmal_admin_session')
        max_age = getattr(settings, 'ADMIN_SESSION_HOURS', 24) * 3600
        response.set_cookie(
            key=cookie_name,
            value=session.token,
            max_age=max_age,
            httponly=True,
            secure=not settings.DEBUG,
            samesite='Lax',
            path='/',
        )
        return response


class AdminDashboardStatsView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def get(self, request):
        total_website = WebsiteProject.objects.count()
        published_website = WebsiteProject.objects.filter(is_published=True).count()
        total_graphic = GraphicDesign.objects.count()
        published_graphic = GraphicDesign.objects.filter(is_published=True).count()

        # Total uploaded posters = graphic design covers + all gallery poster images
        covers_count = GraphicDesign.objects.exclude(cover_image='').count()
        gallery_count = GraphicDesignImage.objects.count()
        total_posters = covers_count + gallery_count

        recent_activities = ActivityLogSerializer(ActivityLog.objects.all()[:12], many=True).data

        is_vercel = bool(getattr(settings, 'IS_VERCEL', False))
        is_ephemeral_db = bool(getattr(settings, 'IS_EPHEMERAL_DB', False))
        has_blob_storage = bool(getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip())
        has_supabase_storage = bool(getattr(settings, 'HAS_SUPABASE_STORAGE', False))
        has_persistent_media = has_supabase_storage or has_blob_storage
        media_provider = getattr(settings, 'MEDIA_STORAGE_PROVIDER', 'local')
        db_engine = str(settings.DATABASES.get('default', {}).get('ENGINE', ''))
        is_postgres = 'postgresql' in db_engine or 'postgis' in db_engine

        return Response(
            {
                'total_website_projects': total_website,
                'published_website_projects': published_website,
                'total_graphic_designs': total_graphic,
                'published_graphic_designs': published_graphic,
                'total_uploaded_posters': total_posters,
                'total_published_projects': published_website + published_graphic,
                'recent_activities': recent_activities,
                'storage_info': {
                    'is_vercel': is_vercel,
                    'is_ephemeral_db': is_ephemeral_db,
                    'has_blob_storage': has_blob_storage,
                    'has_supabase_storage': has_supabase_storage,
                    'has_persistent_media': has_persistent_media,
                    'media_storage_provider': media_provider,
                    'database_engine': 'postgresql' if is_postgres else 'sqlite',
                    'supabase_configured': bool(is_postgres and has_supabase_storage),
                    'is_permanent': (not is_ephemeral_db) and (not is_vercel or has_persistent_media),
                },
            }
        )


# =============================================================================
# WEBSITE DEVELOPMENT PROJECTS API
# =============================================================================

class WebsiteProjectListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsPortfolioAdmin()]

    def get(self, request):
        qs = WebsiteProject.objects.all()
        if not (is_admin_request(request) and request.query_params.get('scope') == 'admin'):
            qs = qs.filter(is_published=True)
        serializer = WebsiteProjectSerializer(qs, many=True)
        return Response({'projects': serializer.data, 'count': len(serializer.data)})

    def post(self, request):
        require_persistent_database_in_production()
        data = request.data.copy()

        # Handle thumbnail upload if provided (multipart file or pre-uploaded Blob URL)
        thumbnail_file = request.FILES.get('thumbnail_file') or request.FILES.get('thumbnail')
        if thumbnail_file:
            saved_path = save_uploaded_image(thumbnail_file, 'website_projects')
            data['thumbnail'] = saved_path
        elif isinstance(data.get('thumbnail'), str) and data.get('thumbnail', '').strip().startswith('https://'):
            clean_url, _ = validate_registered_blob_url(
                data['thumbnail'],
                allowed_folders=('website_projects',),
            )
            data['thumbnail'] = clean_url

        if 'is_published' in data:
            data['is_published'] = parse_bool_field(data.get('is_published'), True)
        if 'display_order' in data:
            data['display_order'] = parse_int_field(data.get('display_order'), 0)

        serializer = WebsiteProjectSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        project = serializer.save()

        log_activity(
            request.user,
            'created',
            'website_project',
            project.title,
            'Published' if project.is_published else 'Saved as draft',
        )
        return Response(WebsiteProjectSerializer(project).data, status=status.HTTP_201_CREATED)


class WebsiteProjectDetailView(APIView):
    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsPortfolioAdmin()]

    def get_object(self, request, pk: int) -> WebsiteProject:
        project = get_object_or_404(WebsiteProject, pk=pk)
        if not project.is_published and not is_admin_request(request):
            raise Http404('Project not found')
        return project

    def get(self, request, pk: int):
        project = self.get_object(request, pk)
        return Response(WebsiteProjectSerializer(project).data)

    def _update(self, request, pk: int, partial: bool):
        require_persistent_database_in_production()
        project = get_object_or_404(WebsiteProject, pk=pk)
        old_thumbnail = project.thumbnail
        data = request.data.copy()

        thumbnail_file = request.FILES.get('thumbnail_file') or request.FILES.get('thumbnail')
        if thumbnail_file:
            saved_path = save_uploaded_image(thumbnail_file, 'website_projects')
            data['thumbnail'] = saved_path
        elif isinstance(data.get('thumbnail'), str) and data.get('thumbnail', '').strip().startswith('https://'):
            clean_url, _ = validate_registered_blob_url(
                data['thumbnail'],
                allowed_folders=('website_projects',),
            )
            data['thumbnail'] = clean_url
        elif 'thumbnail' in data and not isinstance(data.get('thumbnail'), str):
            data.pop('thumbnail', None)

        if 'is_published' in data:
            data['is_published'] = parse_bool_field(data.get('is_published'), project.is_published)
        if 'display_order' in data:
            data['display_order'] = parse_int_field(data.get('display_order'), project.display_order)

        serializer = WebsiteProjectSerializer(project, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()

        if (thumbnail_file or (isinstance(data.get('thumbnail'), str) and data.get('thumbnail'))) and old_thumbnail and old_thumbnail != updated.thumbnail:
            delete_uploaded_image(old_thumbnail)

        log_activity(
            request.user,
            'updated',
            'website_project',
            updated.title,
            'Published' if updated.is_published else 'Unpublished',
        )
        return Response(WebsiteProjectSerializer(updated).data)

    def put(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def delete(self, request, pk: int):
        require_persistent_database_in_production()
        project = get_object_or_404(WebsiteProject, pk=pk)
        title = project.title
        old_thumbnail = project.thumbnail
        project.delete()
        delete_uploaded_image(old_thumbnail)
        log_activity(request.user, 'deleted', 'website_project', title, 'Removed website project')
        return Response({'message': f'Website project "{title}" deleted.'}, status=status.HTTP_200_OK)


class WebsiteProjectReorderView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def post(self, request):
        items = request.data.get('order', [])
        if not isinstance(items, list):
            raise ValidationError({'order': 'Must be a list of {id, display_order} objects.'})
        for entry in items:
            pid = entry.get('id')
            order = parse_int_field(entry.get('display_order'), 0)
            if pid is not None:
                WebsiteProject.objects.filter(pk=pid).update(display_order=order)
        log_activity(request.user, 'reordered', 'website_project', 'Website Projects', f'Updated order for {len(items)} items')
        return Response({'message': 'Display order updated.'})


# =============================================================================
# GRAPHIC DESIGN & POSTERS API
# =============================================================================

class GraphicDesignListCreateView(APIView):
    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsPortfolioAdmin()]

    def get(self, request):
        qs = GraphicDesign.objects.prefetch_related('gallery_images').all()
        if not (is_admin_request(request) and request.query_params.get('scope') == 'admin'):
            qs = qs.filter(is_published=True)
        category = request.query_params.get('category', '').strip()
        if category and category.lower() != 'all':
            qs = qs.filter(category__iexact=category)
        serializer = GraphicDesignSerializer(qs, many=True)
        return Response({'designs': serializer.data, 'count': len(serializer.data)})

    def post(self, request):
        require_persistent_database_in_production()
        data = request.data.copy()

        cover_file = request.FILES.get('cover_image_file') or request.FILES.get('cover_image')
        if cover_file:
            data['cover_image'] = save_uploaded_image(cover_file, 'graphic_covers')
            if not str(data.get('title', '')).strip():
                data['title'] = Path(cover_file.name).stem[:120] or 'Poster'
        elif not str(data.get('title', '')).strip():
            data['title'] = 'Poster'

        if 'is_published' in data:
            data['is_published'] = parse_bool_field(data.get('is_published'), True)
        if 'display_order' in data:
            data['display_order'] = parse_int_field(data.get('display_order'), 0)

        serializer = GraphicDesignSerializer(data=data)
        serializer.is_valid(raise_exception=True)
        design = serializer.save()

        # Save multiple uploaded gallery images if provided
        gallery_files = request.FILES.getlist('gallery_images') + request.FILES.getlist('gallery_images[]')
        for idx, img_file in enumerate(gallery_files):
            saved_path = save_uploaded_image(img_file, 'graphic_gallery')
            GraphicDesignImage.objects.create(
                design=design,
                image_path=saved_path,
                display_order=idx,
            )

        # If no cover was given explicitly but gallery images were uploaded, promote first gallery image as cover preview
        if not design.cover_image and design.gallery_images.exists():
            first_img = design.gallery_images.first()
            design.cover_image = first_img.image_path
            design.save(update_fields=['cover_image'])

        log_activity(
            request.user,
            'created',
            'graphic_design',
            design.title,
            f'Category: {design.category} ({len(gallery_files)} gallery image(s))',
        )
        return Response(GraphicDesignSerializer(design).data, status=status.HTTP_201_CREATED)


class GraphicDesignDetailView(APIView):
    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsPortfolioAdmin()]

    def get_object(self, request, pk: int) -> GraphicDesign:
        design = get_object_or_404(GraphicDesign.objects.prefetch_related('gallery_images'), pk=pk)
        if not design.is_published and not is_admin_request(request):
            raise Http404('Design not found')
        return design

    def get(self, request, pk: int):
        design = self.get_object(request, pk)
        return Response(GraphicDesignSerializer(design).data)

    def _update(self, request, pk: int, partial: bool):
        require_persistent_database_in_production()
        design = get_object_or_404(GraphicDesign.objects.prefetch_related('gallery_images'), pk=pk)
        old_cover = design.cover_image
        data = request.data.copy()

        cover_file = request.FILES.get('cover_image_file') or request.FILES.get('cover_image')
        if cover_file:
            data['cover_image'] = save_uploaded_image(cover_file, 'graphic_covers')
        elif 'cover_image' in data and not isinstance(data.get('cover_image'), str):
            data.pop('cover_image', None)

        if 'is_published' in data:
            data['is_published'] = parse_bool_field(data.get('is_published'), design.is_published)
        if 'display_order' in data:
            data['display_order'] = parse_int_field(data.get('display_order'), design.display_order)

        serializer = GraphicDesignSerializer(design, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()

        if cover_file and old_cover and old_cover != updated.cover_image:
            # Only delete old cover if it is not also referenced in gallery_images
            if not updated.gallery_images.filter(image_path=old_cover).exists():
                delete_uploaded_image(old_cover)

        # Append any newly uploaded gallery images
        gallery_files = request.FILES.getlist('gallery_images') + request.FILES.getlist('gallery_images[]')
        existing_count = updated.gallery_images.count()
        for idx, img_file in enumerate(gallery_files):
            saved_path = save_uploaded_image(img_file, 'graphic_gallery')
            GraphicDesignImage.objects.create(
                design=updated,
                image_path=saved_path,
                display_order=existing_count + idx,
            )

        log_activity(
            request.user,
            'updated',
            'graphic_design',
            updated.title,
            'Published' if updated.is_published else 'Unpublished',
        )
        return Response(GraphicDesignSerializer(updated).data)

    def put(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def patch(self, request, pk: int):
        return self._update(request, pk, partial=True)

    def delete(self, request, pk: int):
        require_persistent_database_in_production()
        design = get_object_or_404(GraphicDesign.objects.prefetch_related('gallery_images'), pk=pk)
        title = design.title
        paths_to_remove = [img.image_path for img in design.gallery_images.all()]
        if design.cover_image:
            paths_to_remove.append(design.cover_image)
        design.delete()
        for p in set(paths_to_remove):
            delete_uploaded_image(p)
        log_activity(request.user, 'deleted', 'graphic_design', title, 'Removed graphic design & gallery images')
        return Response({'message': f'Graphic design "{title}" deleted.'}, status=status.HTTP_200_OK)


class GraphicDesignGalleryUploadView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def post(self, request, pk: int):
        design = get_object_or_404(GraphicDesign, pk=pk)
        files = request.FILES.getlist('images') + request.FILES.getlist('gallery_images') + request.FILES.getlist('gallery_images[]')
        if not files:
            raise ValidationError({'images': 'Please upload at least one image file.'})

        existing_count = design.gallery_images.count()
        created = []
        for idx, img_file in enumerate(files):
            saved_path = save_uploaded_image(img_file, 'graphic_gallery')
            img_obj = GraphicDesignImage.objects.create(
                design=design,
                image_path=saved_path,
                caption=str(request.data.get('caption', '')).strip()[:255],
                display_order=existing_count + idx,
            )
            created.append(img_obj)

        log_activity(
            request.user,
            'uploaded',
            'graphic_design',
            design.title,
            f'Added {len(created)} gallery image(s)',
        )
        return Response(
            {'images': GraphicDesignImageSerializer(created, many=True).data},
            status=status.HTTP_201_CREATED,
        )


class GraphicDesignGalleryDeleteView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def delete(self, request, pk: int, image_id: int):
        design = get_object_or_404(GraphicDesign, pk=pk)
        img_obj = get_object_or_404(GraphicDesignImage, pk=image_id, design=design)
        path = img_obj.image_path
        img_obj.delete()
        if design.cover_image != path:
            delete_uploaded_image(path)
        log_activity(request.user, 'deleted', 'media', design.title, 'Removed gallery image')
        return Response({'message': 'Gallery image deleted.'})


class AdminBlobUploadAuthView(APIView):
    """
    Returns client-upload configuration and a short-lived HMAC-signed upload grant
    for authenticated admins. Never exposes BLOB_READ_WRITE_TOKEN to the browser.

    Direct Vercel Blob client upload is enabled automatically on BOTH localhost and
    Vercel production whenever BLOB_READ_WRITE_TOKEN is configured on the server.
    """

    permission_classes = [IsPortfolioAdmin]

    def post(self, request):
        requested_folder = str(request.data.get('folder', '')).strip()
        if requested_folder and requested_folder not in UPLOAD_FOLDERS:
            raise ValidationError({'folder': f'Invalid upload folder "{requested_folder}".'})

        allowed_folders = [requested_folder] if requested_folder else list(UPLOAD_FOLDERS.keys())
        has_blob_token = bool(getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip())
        is_vercel = bool(getattr(settings, 'IS_VERCEL', False))

        if has_blob_token:
            max_bytes = getattr(settings, 'MAX_BLOB_UPLOAD_BYTES', 50 * 1024 * 1024)
            max_mb = getattr(settings, 'MAX_BLOB_UPLOAD_MB', 50)
            grant_token = create_upload_grant_token(
                request.user,
                allowed_folders=allowed_folders,
                max_bytes=max_bytes,
                ttl_seconds=600,
            )
            return Response(
                {
                    'mode': 'vercel_blob',
                    'handle_upload_url': '/api/blob-upload',
                    'grant_token': grant_token,
                    'max_file_size_bytes': max_bytes,
                    'max_file_size_mb': max_mb,
                    'allowed_mime_types': ALLOWED_MIME_TYPES,
                    'allowed_extensions': sorted(ALLOWED_EXTENSIONS),
                    'folders': UPLOAD_FOLDERS,
                },
                status=status.HTTP_200_OK,
            )

        if is_vercel:
            return Response(
                {
                    'mode': 'misconfigured',
                    'detail': (
                        'Direct Vercel Blob uploads require BLOB_READ_WRITE_TOKEN in Vercel '
                        'Project Environment Variables. Server-proxied uploads over 4.5 MB are '
                        'blocked by Vercel with HTTP 413.'
                    ),
                    'handle_upload_url': None,
                    'grant_token': None,
                    'max_file_size_bytes': 4 * 1024 * 1024,
                    'max_file_size_mb': 4,
                    'allowed_mime_types': ALLOWED_MIME_TYPES,
                    'allowed_extensions': sorted(ALLOWED_EXTENSIONS),
                    'folders': UPLOAD_FOLDERS,
                },
                status=status.HTTP_200_OK,
            )

        max_bytes = getattr(settings, 'MAX_UPLOAD_SIZE_BYTES', 50 * 1024 * 1024)
        max_mb = getattr(settings, 'MAX_UPLOAD_SIZE_MB', 50)
        return Response(
            {
                'mode': 'local_direct',
                'handle_upload_url': None,
                'grant_token': None,
                'max_file_size_bytes': max_bytes,
                'max_file_size_mb': max_mb,
                'allowed_mime_types': ALLOWED_MIME_TYPES,
                'allowed_extensions': sorted(ALLOWED_EXTENSIONS),
                'folders': UPLOAD_FOLDERS,
            },
            status=status.HTTP_200_OK,
        )


class BlobClientUploadView(APIView):
    """
    Django-native `@vercel/blob/client` `handleUpload` endpoint at `/api/blob-upload`.
    Enables real Direct Browser -> Vercel Blob client uploads on localhost:8001 as well
    as acting as a parity implementation alongside `api/blob-upload.mjs` on Vercel.
    """

    permission_classes = [AllowAny]

    def post(self, request):
        body = request.data if isinstance(request.data, dict) else {}
        event_type = body.get('type')
        if not event_type:
            return Response(
                {'error': 'Missing Vercel Blob handleUpload event type.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
        if not blob_token:
            return Response(
                {'error': 'Vercel Blob storage is not configured on the server (missing BLOB_READ_WRITE_TOKEN).'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if event_type == 'blob.upload-completed':
            # DB records are registered by authenticated Admin UI immediately upon upload completion.
            return Response({'type': event_type, 'response': 'ok'}, status=status.HTTP_200_OK)

        if event_type != 'blob.generate-client-token':
            return Response({'error': 'Invalid Vercel Blob upload event type.'}, status=status.HTTP_400_BAD_REQUEST)

        # 1. Authenticate admin via HMAC grant header OR active AdminSession cookie/Bearer
        grant_header = request.headers.get('X-Admin-Upload-Grant', '').strip()
        grant_payload = verify_upload_grant_token(grant_header) if grant_header else None
        if grant_payload:
            allowed_folders = grant_payload.get('allowed_folders') or list(UPLOAD_FOLDERS.keys())
            grant_max = grant_payload.get('max_bytes')
        elif is_admin_request(request):
            allowed_folders = list(UPLOAD_FOLDERS.keys())
            grant_max = None
        else:
            return Response(
                {'error': 'Admin authentication required to upload portfolio media.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        payload = body.get('payload') or {}
        pathname = payload.get('pathname', '')
        raw_client_payload = payload.get('clientPayload')

        try:
            _, clean_pathname = validate_blob_upload_pathname(pathname, allowed_folders=allowed_folders)
        except ValidationError as exc:
            msg = exc.detail[0] if isinstance(exc.detail, list) else str(exc.detail)
            return Response({'error': str(msg)}, status=status.HTTP_400_BAD_REQUEST)

        max_bytes = getattr(settings, 'MAX_BLOB_UPLOAD_BYTES', 50 * 1024 * 1024)
        if isinstance(grant_max, (int, float)) and grant_max > 0:
            max_bytes = min(int(grant_max), max_bytes)

        if raw_client_payload:
            try:
                import json as _json
                meta = _json.loads(raw_client_payload) if isinstance(raw_client_payload, str) else raw_client_payload
            except Exception:
                return Response({'error': 'Invalid upload metadata payload.'}, status=status.HTTP_400_BAD_REQUEST)

            if isinstance(meta, dict):
                file_size = meta.get('fileSize')
                if file_size is not None:
                    try:
                        size_int = int(file_size)
                    except (TypeError, ValueError):
                        return Response({'error': 'Invalid file size metadata.'}, status=status.HTTP_400_BAD_REQUEST)
                    if size_int <= 0:
                        return Response({'error': 'File appears empty or invalid.'}, status=status.HTTP_400_BAD_REQUEST)
                    if size_int > max_bytes:
                        limit_mb = round(max_bytes / (1024 * 1024), 1)
                        return Response(
                            {'error': f'File size exceeds the maximum allowed limit of {limit_mb} MB.'},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                ctype = meta.get('contentType')
                if ctype and str(ctype).lower() not in ALLOWED_MIME_TYPES:
                    return Response(
                        {'error': f'Unsupported image MIME type "{ctype}". Allowed: JPEG, PNG, WebP, AVIF.'},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        try:
            client_token = generate_vercel_blob_client_token(
                pathname=clean_pathname,
                read_write_token=blob_token,
                allowed_content_types=ALLOWED_MIME_TYPES,
                maximum_size_in_bytes=max_bytes,
                add_random_suffix=True,
                allow_overwrite=False,
                cache_control_max_age=31536000,
            )
        except ValidationError as exc:
            msg = exc.detail[0] if isinstance(exc.detail, list) else str(exc.detail)
            return Response({'error': str(msg)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                'type': 'blob.generate-client-token',
                'clientToken': client_token,
            },
            status=status.HTTP_200_OK,
        )


class GraphicDesignRegisterBlobView(APIView):
    """
    Registers a poster image already uploaded directly from the browser to Vercel Blob
    (bypassing the 4.5 MB Vercel Serverless payload limit) as a GraphicDesign DB record.
    """

    permission_classes = [IsPortfolioAdmin]

    def post(self, request):
        require_persistent_database_in_production()
        raw_items = request.data.get('items')
        if raw_items is None:
            raw_items = [request.data]
        if not isinstance(raw_items, list) or not raw_items:
            raise ValidationError({'items': 'Provide at least one uploaded poster blob record.'})

        max_blob_bytes = getattr(settings, 'MAX_BLOB_UPLOAD_BYTES', 50 * 1024 * 1024)
        max_order = (
            GraphicDesign.objects.order_by('-display_order')
            .values_list('display_order', flat=True)
            .first()
            or 0
        )

        created = []
        for idx, item in enumerate(raw_items, start=1):
            if not isinstance(item, dict):
                raise ValidationError({'items': 'Each uploaded poster entry must be a JSON object.'})

            clean_url, pathname = validate_registered_blob_url(
                item.get('url', ''),
                allowed_folders=('graphic_gallery', 'graphic_covers'),
            )

            size_bytes = item.get('size_bytes')
            if size_bytes is not None and size_bytes != '':
                try:
                    size_int = int(size_bytes)
                except (TypeError, ValueError):
                    raise ValidationError({'size_bytes': 'Invalid file size value.'})
                if size_int <= 0 or size_int > max_blob_bytes:
                    max_mb = getattr(settings, 'MAX_BLOB_UPLOAD_MB', 50)
                    raise ValidationError({'size_bytes': f'File size must be between 1 byte and {max_mb} MB.'})

            raw_title = str(item.get('title') or '').strip()
            if not raw_title:
                raw_title = humanize_filename(pathname)
            title = raw_title[:200]
            category = str(item.get('category') or '').strip()[:100] or 'Poster Design'
            seo_description = str(item.get('seo_description') or '').strip()[:320]
            alt_text = str(item.get('alt_text') or '').strip()[:300]
            width_val = parse_int_field(item.get('width') or item.get('image_width'), 0) or None
            height_val = parse_int_field(item.get('height') or item.get('image_height'), 0) or None
            is_published = parse_bool_field(item.get('is_published'), True)

            design = GraphicDesign.objects.create(
                title=title,
                description=seo_description,
                seo_description=seo_description,
                alt_text=alt_text,
                category=category,
                cover_image=clean_url,
                image_width=width_val,
                image_height=height_val,
                is_published=is_published,
                display_order=max_order + idx,
            )
            created.append(design)

        log_activity(
            request.user,
            'uploaded',
            'graphic_design',
            f'{len(created)} poster(s)',
            'Direct Vercel Blob upload to Graphic Design gallery',
        )
        return Response(
            {
                'design': GraphicDesignSerializer(created[0]).data if len(created) == 1 else None,
                'designs': GraphicDesignSerializer(created, many=True).data,
                'count': len(created),
            },
            status=status.HTTP_201_CREATED,
        )


class AdminMediaRegisterBlobView(APIView):
    """Logs and acknowledges a direct Vercel Blob upload performed from the Media Library."""

    permission_classes = [IsPortfolioAdmin]

    def post(self, request):
        folder_key = str(request.data.get('folder', 'graphic_gallery')).strip()
        if folder_key not in UPLOAD_FOLDERS:
            raise ValidationError({'folder': f'Invalid upload folder "{folder_key}".'})

        clean_url, pathname = validate_registered_blob_url(
            request.data.get('url', ''),
            allowed_folders=(folder_key,),
        )
        filename = Path(pathname).name
        log_activity(request.user, 'uploaded', 'media', filename, f'Direct Vercel Blob upload ({folder_key})')
        return Response(
            {
                'uploaded': {
                    'url': clean_url,
                    'pathname': pathname,
                    'folder': folder_key,
                    'name': filename,
                }
            },
            status=status.HTTP_201_CREATED,
        )


class GraphicDesignBulkUploadView(APIView):
    """Upload multiple graphic design poster images directly without requiring text/descriptions."""

    permission_classes = [IsPortfolioAdmin]

    def post(self, request):
        require_persistent_database_in_production()
        files = (
            request.FILES.getlist('images')
            + request.FILES.getlist('posters')
            + request.FILES.getlist('files')
            + request.FILES.getlist('gallery_images')
        )
        if not files:
            raise ValidationError({'images': 'Please select at least one poster image to upload.'})

        is_published = parse_bool_field(request.data.get('is_published'), True)
        req_title = str(request.data.get('title', '')).strip()
        req_category = str(request.data.get('category', '')).strip() or 'Poster Design'
        req_seo_desc = str(request.data.get('seo_description', '')).strip()[:320]
        req_alt_text = str(request.data.get('alt_text', '')).strip()[:300]
        req_width = parse_int_field(request.data.get('image_width') or request.data.get('width'), 0) or None
        req_height = parse_int_field(request.data.get('image_height') or request.data.get('height'), 0) or None

        max_order = GraphicDesign.objects.order_by('-display_order').values_list('display_order', flat=True).first() or 0
        created = []

        for idx, img_file in enumerate(files, start=1):
            img_w, img_h = req_width, req_height
            if not (img_w and img_h):
                try:
                    img_file.seek(0)
                    with Image.open(img_file) as pil_im:
                        img_w, img_h = pil_im.width, pil_im.height
                except Exception:
                    pass
                finally:
                    try:
                        img_file.seek(0)
                    except Exception:
                        pass

            saved_url = save_uploaded_image(img_file, 'graphic_gallery')
            inferred_title = humanize_filename(img_file.name or '')
            chosen_title = req_title if (req_title and len(files) == 1) else (inferred_title or f'Poster {max_order + idx}')
            design = GraphicDesign.objects.create(
                title=chosen_title,
                description=req_seo_desc,
                seo_description=req_seo_desc,
                alt_text=req_alt_text,
                category=req_category,
                cover_image=saved_url,
                image_width=img_w,
                image_height=img_h,
                is_published=is_published,
                display_order=max_order + idx,
            )
            created.append(design)

        log_activity(
            request.user,
            'uploaded',
            'graphic_design',
            f'{len(created)} poster(s)',
            'Uploaded to image-only Graphic Design gallery',
        )
        return Response(
            {'designs': GraphicDesignSerializer(created, many=True).data, 'count': len(created)},
            status=status.HTTP_201_CREATED,
        )


class GraphicDesignReorderView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def post(self, request):
        items = request.data.get('order', [])
        if not isinstance(items, list):
            raise ValidationError({'order': 'Must be a list of {id, display_order} objects.'})
        for entry in items:
            did = entry.get('id')
            order = parse_int_field(entry.get('display_order'), 0)
            if did is not None:
                GraphicDesign.objects.filter(pk=did).update(display_order=order)
        log_activity(request.user, 'reordered', 'graphic_design', 'Graphic Designs', f'Updated order for {len(items)} items')
        return Response({'message': 'Display order updated.'})


# =============================================================================
# MEDIA LIBRARY API
# =============================================================================

class AdminMediaLibraryView(APIView):
    permission_classes = [IsPortfolioAdmin]

    @staticmethod
    def _folder_from_pathname(pathname: str) -> str:
        clean = pathname.lstrip('/')
        for folder_key, rel_dir in UPLOAD_FOLDERS.items():
            if clean.startswith(f'{rel_dir}/'):
                return folder_key
        return 'graphic_gallery'

    def get(self, request):
        used_paths = set(WebsiteProject.objects.values_list('thumbnail', flat=True))
        used_paths.update(GraphicDesign.objects.values_list('cover_image', flat=True))
        used_paths.update(GraphicDesignImage.objects.values_list('image_path', flat=True))

        items = []
        if getattr(settings, 'HAS_SUPABASE_STORAGE', False):
            try:
                cloud_files = list_supabase_storage_files()
            except Exception as exc:
                return Response(
                    {'detail': f'Unable to read Supabase Storage: {exc}'},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
            for f in cloud_files:
                items.append(
                    {
                        'name': f['name'],
                        'url': f['url'],
                        'folder': f['folder'],
                        'size_bytes': f['size_bytes'],
                        'dimensions': '',
                        'in_use': f['url'] in used_paths,
                        'modified_at': f['modified_at'],
                        'storage': 'supabase_storage',
                    }
                )
            return Response({'media': items, 'count': len(items), 'storage': 'supabase_storage'})

        blob_token = getattr(settings, 'BLOB_READ_WRITE_TOKEN', '').strip()
        if blob_token:
            try:
                blobs = list_uploaded_blobs(prefix='uploads/')
            except Exception as exc:
                return Response(
                    {'detail': f'Unable to read Vercel Blob storage: {exc}'},
                    status=status.HTTP_502_BAD_GATEWAY,
                )
            blobs.sort(key=lambda b: b.get('uploadedAt', ''), reverse=True)
            for b in blobs:
                blob_url = b.get('url', '')
                pathname = b.get('pathname', '')
                if not blob_url:
                    continue
                items.append(
                    {
                        'name': Path(pathname).name if pathname else Path(blob_url).name,
                        'url': blob_url,
                        'folder': self._folder_from_pathname(pathname),
                        'size_bytes': int(b.get('size') or 0),
                        'dimensions': '',
                        'in_use': blob_url in used_paths,
                        'modified_at': b.get('uploadedAt', ''),
                        'storage': 'vercel_blob',
                    }
                )
            return Response({'media': items, 'count': len(items), 'storage': 'vercel_blob'})

        media_root = Path(settings.MEDIA_ROOT)
        for folder_key, rel_dir in UPLOAD_FOLDERS.items():
            folder_path = media_root / rel_dir
            if not folder_path.exists():
                continue
            for file_path in sorted(folder_path.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
                if not file_path.is_file():
                    continue
                url_path = f'/media/{rel_dir}/{file_path.name}'
                stat = file_path.stat()
                dims = ''
                try:
                    with Image.open(file_path) as im:
                        dims = f'{im.width}x{im.height}'
                except Exception:
                    dims = ''
                items.append(
                    {
                        'name': file_path.name,
                        'url': url_path,
                        'folder': folder_key,
                        'size_bytes': stat.st_size,
                        'dimensions': dims,
                        'in_use': url_path in used_paths,
                        'modified_at': datetime.fromtimestamp(stat.st_mtime).isoformat(),
                        'storage': 'local',
                    }
                )

        return Response({'media': items, 'count': len(items), 'storage': 'local'})

    def post(self, request):
        folder_key = str(request.data.get('folder', 'graphic_gallery')).strip()
        if folder_key not in UPLOAD_FOLDERS:
            folder_key = 'graphic_gallery'
        files = request.FILES.getlist('files') + request.FILES.getlist('file')
        if not files:
            raise ValidationError({'files': 'Please select at least one image to upload.'})

        uploaded = []
        for f in files:
            url_path = save_uploaded_image(f, folder_key)
            uploaded.append({'url': url_path, 'folder': folder_key, 'name': Path(url_path).name})

        log_activity(request.user, 'uploaded', 'media', f'{len(uploaded)} file(s)', f'Folder: {folder_key}')
        return Response({'uploaded': uploaded}, status=status.HTTP_201_CREATED)

    def delete(self, request):
        url_path = str(request.data.get('url', '') or request.query_params.get('url', '')).strip()
        if not (url_path.startswith('/media/uploads/') or is_cloud_media_url(url_path)):
            raise ValidationError({'url': 'Invalid media file path.'})

        # Detach from records if referenced
        WebsiteProject.objects.filter(thumbnail=url_path).update(thumbnail='')
        GraphicDesign.objects.filter(cover_image=url_path).update(cover_image='')
        GraphicDesignImage.objects.filter(image_path=url_path).delete()

        deleted = delete_uploaded_image(url_path)
        if not deleted:
            return Response({'detail': 'File not found.'}, status=status.HTTP_404_NOT_FOUND)

        log_activity(request.user, 'deleted', 'media', Path(url_path).name, 'Deleted from Media Library')
        return Response({'message': 'Media file deleted.'})


# =============================================================================
# SITE SETTINGS API
# =============================================================================

class SiteSettingsView(APIView):
    def get_permissions(self):
        if self.request.method == 'GET':
            return [AllowAny()]
        return [IsPortfolioAdmin()]

    def get(self, request):
        settings_obj = SiteSettings.get_solo()
        return Response(SiteSettingsSerializer(settings_obj).data)

    def put(self, request):
        require_persistent_database_in_production()
        settings_obj = SiteSettings.get_solo()
        serializer = SiteSettingsSerializer(settings_obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        updated = serializer.save()
        log_activity(request.user, 'updated', 'settings', 'Site Settings', 'Updated portfolio site settings')
        return Response(SiteSettingsSerializer(updated).data)

    def patch(self, request):
        return self.put(request)


# =============================================================================
# SIMPLIFIED 3-FIELD CONTACT INQUIRIES API (Full Name, Subject, Contact Number)
# =============================================================================

class ContactInquiryCreateView(APIView):
    """Public endpoint storing 3-field Contact form submissions securely in DB."""

    permission_classes = [AllowAny]

    def post(self, request):
        serializer = ContactInquirySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        inquiry = serializer.save()
        log_activity(
            None,
            'received',
            'inquiry',
            inquiry.subject,
            f'From {inquiry.full_name} ({inquiry.contact_number})',
        )
        return Response(
            {
                'message': 'Thank you! Your inquiry has been saved. Ajmal will reach out shortly.',
                'inquiry': ContactInquirySerializer(inquiry).data,
            },
            status=status.HTTP_201_CREATED,
        )


class AdminContactInquiryListView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def get(self, request):
        qs = ContactInquiry.objects.all()
        return Response(
            {
                'inquiries': ContactInquirySerializer(qs, many=True).data,
                'count': qs.count(),
                'unread_count': qs.filter(is_read=False).count(),
            }
        )


class AdminContactInquiryDetailView(APIView):
    permission_classes = [IsPortfolioAdmin]

    def patch(self, request, pk: int):
        inquiry = get_object_or_404(ContactInquiry, pk=pk)
        if 'is_read' in request.data:
            inquiry.is_read = parse_bool_field(request.data.get('is_read'), True)
            inquiry.save(update_fields=['is_read'])
        return Response(ContactInquirySerializer(inquiry).data)

    def delete(self, request, pk: int):
        inquiry = get_object_or_404(ContactInquiry, pk=pk)
        subj = inquiry.subject
        inquiry.delete()
        log_activity(request.user, 'deleted', 'inquiry', subj, 'Deleted contact inquiry')
        return Response({'message': 'Inquiry deleted.'}, status=status.HTTP_200_OK)
