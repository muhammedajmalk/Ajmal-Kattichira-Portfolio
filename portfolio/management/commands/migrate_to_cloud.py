"""
Non-destructive cloud migration command.
Transfers records from local SQLite (db.sqlite3) or a JSON snapshot into the
currently configured PostgreSQL database (DATABASE_URL) and uploads any local
/media/uploads/* images to Vercel Blob (BLOB_READ_WRITE_TOKEN) without deleting
any existing records in the target database.
"""
import json
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from portfolio.models import (
    Admin,
    GraphicDesign,
    GraphicDesignImage,
    SiteSettings,
    WebsiteProject,
)
from portfolio.validators import is_cloud_media_url, upload_local_file_to_cloud


class Command(BaseCommand):
    help = 'Safely migrate existing SQLite/JSON portfolio records and uploaded media to PostgreSQL + Vercel Blob without deleting existing data.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--sqlite',
            default=str(Path(settings.BASE_DIR) / 'db.sqlite3'),
            help='Path to source SQLite database file (default: db.sqlite3).',
        )
        parser.add_argument(
            '--json-file',
            default='',
            help='Optional JSON snapshot containing website_projects and graphic_designs arrays.',
        )
        parser.add_argument(
            '--skip-admins',
            action='store_true',
            help='Do not migrate Admin accounts from SQLite.',
        )

    def _migrate_image_if_local(self, image_path: str, folder_key: str) -> str:
        if not image_path or is_cloud_media_url(image_path):
            return image_path
        if not image_path.startswith('/media/uploads/'):
            return image_path
        if not getattr(settings, 'HAS_PERSISTENT_MEDIA', False):
            return image_path

        rel = image_path[len('/media/'):]
        local_candidate = Path(settings.BASE_DIR) / 'media' / rel
        if not local_candidate.is_file():
            return image_path

        cloud_url = upload_local_file_to_cloud(local_candidate, folder_key)
        self.stdout.write(f'  Uploaded {image_path} -> {cloud_url}')
        return cloud_url

    def _import_from_sqlite(self, sqlite_path: Path, skip_admins: bool) -> None:
        if not sqlite_path.is_file():
            raise CommandError(f'SQLite source not found: {sqlite_path}')

        conn = sqlite3.connect(str(sqlite_path))
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        # 1. Admins (preserve password hash directly; never overwrite existing admin with same username)
        if not skip_admins:
            try:
                rows = cur.execute('SELECT * FROM portfolio_admin').fetchall()
            except sqlite3.OperationalError:
                rows = []
            for row in rows:
                if not Admin.objects.filter(username__iexact=row['username']).exists():
                    Admin.objects.create(
                        username=row['username'],
                        email=row['email'] or '',
                        full_name=row['full_name'] or '',
                        password_hash=row['password_hash'],
                        is_active=bool(row['is_active']),
                    )
                    self.stdout.write(self.style.SUCCESS(f'Migrated admin: {row["username"]}'))

        # 2. SiteSettings (update solo row non-destructively)
        try:
            srow = cur.execute('SELECT * FROM portfolio_site_settings LIMIT 1').fetchone()
        except sqlite3.OperationalError:
            srow = None
        if srow:
            solo = SiteSettings.get_solo()
            for field in (
                'site_name',
                'tagline',
                'hero_bio',
                'contact_email',
                'location',
                'availability',
                'github_url',
                'linkedin_url',
                'instagram_url',
            ):
                if field in srow.keys() and srow[field]:
                    setattr(solo, field, srow[field])
            solo.save()
            self.stdout.write(self.style.SUCCESS('Migrated SiteSettings.'))

        # 3. WebsiteProject (preserve existing records; merge by title)
        try:
            wrows = cur.execute('SELECT * FROM portfolio_website_project ORDER BY display_order, id').fetchall()
        except sqlite3.OperationalError:
            wrows = []
        for row in wrows:
            thumb = self._migrate_image_if_local(row['thumbnail'] or '', 'website_projects')
            techs = json.loads(row['technologies']) if isinstance(row['technologies'], str) else (row['technologies'] or [])
            feats = json.loads(row['features']) if isinstance(row['features'], str) else (row['features'] or [])
            obj, created = WebsiteProject.objects.get_or_create(
                title=row['title'],
                defaults={
                    'description': row['description'] or '',
                    'technologies': techs,
                    'features': feats,
                    'thumbnail': thumb,
                    'live_url': row['live_url'] or '',
                    'github_url': row['github_url'] or '',
                    'is_published': bool(row['is_published']),
                    'display_order': int(row['display_order'] or 0),
                },
            )
            if not created and thumb and thumb != obj.thumbnail and is_cloud_media_url(thumb):
                obj.thumbnail = thumb
                obj.save(update_fields=['thumbnail'])
            self.stdout.write(f'  WebsiteProject [{"created" if created else "preserved"}]: {obj.title}')

        # 4. GraphicDesign & GraphicDesignImage
        try:
            grows = cur.execute('SELECT * FROM portfolio_graphic_design ORDER BY display_order, id').fetchall()
        except sqlite3.OperationalError:
            grows = []
        for row in grows:
            cover = self._migrate_image_if_local(row['cover_image'] or '', 'graphic_covers')
            design, created = GraphicDesign.objects.get_or_create(
                title=row['title'],
                defaults={
                    'description': row['description'] or '',
                    'category': row['category'] or 'Poster Design',
                    'cover_image': cover,
                    'is_published': bool(row['is_published']),
                    'display_order': int(row['display_order'] or 0),
                },
            )
            if not created and cover and cover != design.cover_image and is_cloud_media_url(cover):
                design.cover_image = cover
                design.save(update_fields=['cover_image'])

            img_rows = cur.execute(
                'SELECT * FROM portfolio_graphic_design_image WHERE design_id = ? ORDER BY display_order, id',
                (row['id'],),
            ).fetchall()
            for irow in img_rows:
                img_url = self._migrate_image_if_local(irow['image_path'] or '', 'graphic_gallery')
                if img_url and not design.gallery_images.filter(image_path=img_url).exists():
                    GraphicDesignImage.objects.create(
                        design=design,
                        image_path=img_url,
                        caption=irow['caption'] or '',
                        display_order=int(irow['display_order'] or 0),
                    )
            self.stdout.write(f'  GraphicDesign [{"created" if created else "preserved"}]: {design.title}')

        conn.close()

    def _import_from_json(self, json_path: Path) -> None:
        if not json_path.is_file():
            raise CommandError(f'JSON snapshot not found: {json_path}')
        payload = json.loads(json_path.read_text(encoding='utf-8'))

        for item in payload.get('website_projects', []):
            thumb = self._migrate_image_if_local(item.get('thumbnail', ''), 'website_projects')
            obj, created = WebsiteProject.objects.get_or_create(
                title=item['title'],
                defaults={
                    'description': item.get('description', ''),
                    'technologies': item.get('technologies', []),
                    'features': item.get('features', []),
                    'thumbnail': thumb,
                    'live_url': item.get('live_url', ''),
                    'github_url': item.get('github_url', ''),
                    'is_published': bool(item.get('is_published', True)),
                    'display_order': int(item.get('display_order', 0)),
                },
            )
            self.stdout.write(f'  WebsiteProject [{"created" if created else "preserved"}]: {obj.title}')

        for item in payload.get('graphic_designs', []):
            cover = self._migrate_image_if_local(item.get('cover_image', ''), 'graphic_covers')
            design, created = GraphicDesign.objects.get_or_create(
                title=item['title'],
                defaults={
                    'description': item.get('description', ''),
                    'category': item.get('category', 'Poster Design'),
                    'cover_image': cover,
                    'is_published': bool(item.get('is_published', True)),
                    'display_order': int(item.get('display_order', 0)),
                },
            )
            for idx, gimg in enumerate(item.get('gallery_images', [])):
                img_path = gimg.get('image_path', '') if isinstance(gimg, dict) else str(gimg)
                img_url = self._migrate_image_if_local(img_path, 'graphic_gallery')
                if img_url and not design.gallery_images.filter(image_path=img_url).exists():
                    GraphicDesignImage.objects.create(
                        design=design,
                        image_path=img_url,
                        caption=gimg.get('caption', '') if isinstance(gimg, dict) else '',
                        display_order=int(gimg.get('display_order', idx)) if isinstance(gimg, dict) else idx,
                    )
            self.stdout.write(f'  GraphicDesign [{"created" if created else "preserved"}]: {design.title}')

    def handle(self, *args, **options):
        db_engine = str(settings.DATABASES.get('default', {}).get('ENGINE', ''))
        if 'postgresql' not in db_engine and 'postgis' not in db_engine:
            raise CommandError(
                'Target database is not PostgreSQL. Set DATABASE_URL to your Supabase PostgreSQL URI before running migrate_to_cloud.'
            )

        json_file = options['json_file'].strip()
        if json_file:
            self._import_from_json(Path(json_file))
        else:
            self._import_from_sqlite(Path(options['sqlite']), skip_admins=options['skip_admins'])

        self.stdout.write(self.style.SUCCESS('Cloud migration finished without deleting any existing records.'))
