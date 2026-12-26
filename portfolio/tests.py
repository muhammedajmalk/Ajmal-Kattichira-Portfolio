import io
import shutil
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from .models import Admin, GraphicDesign, GraphicDesignImage, WebsiteProject


def make_test_image(name='test.png', fmt='PNG', size=(120, 120), color=(40, 120, 220)):
    buf = io.BytesIO()
    Image.new('RGB', size, color=color).save(buf, format=fmt)
    buf.seek(0)
    content_type = f'image/{fmt.lower()}'
    return SimpleUploadedFile(name, buf.read(), content_type=content_type)


class PortfolioBackendAPITests(TestCase):
    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.override = override_settings(MEDIA_ROOT=Path(self.temp_media))
        self.override.enable()

        self.admin = Admin.objects.create(
            username='testadmin',
            email='admin@example.com',
            full_name='Test Admin',
            is_active=True,
        )
        self.admin.set_password('SecurePass#2026')
        self.admin.save()

        self.client = APIClient()
        self.public_client = APIClient()

    def tearDown(self):
        self.override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def login_admin(self):
        res = self.client.post(
            '/api/admin/login/',
            {'username': 'testadmin', 'password': 'SecurePass#2026'},
            format='json',
        )
        self.assertEqual(res.status_code, 200)
        return res

    def test_auth_protection_and_login_logout(self):
        # Unauthenticated admin requests must be blocked
        self.assertEqual(self.public_client.get('/api/admin/dashboard/').status_code, 401)
        self.assertEqual(
            self.public_client.post('/api/website-projects/', {'title': 'X', 'description': 'Desc text'}).status_code,
            401,
        )

        # Wrong password rejected
        bad = self.client.post('/api/admin/login/', {'username': 'testadmin', 'password': 'wrong'}, format='json')
        self.assertEqual(bad.status_code, 401)

        # Valid login works and sets HttpOnly cookie
        res = self.login_admin()
        self.assertIn('ajmal_admin_session', res.cookies)
        self.assertEqual(self.client.get('/api/admin/me/').status_code, 200)

        # Logout revokes session
        self.assertEqual(self.client.post('/api/admin/logout/').status_code, 200)
        self.assertEqual(self.client.get('/api/admin/me/').status_code, 401)

    def test_website_project_crud_and_publish_visibility(self):
        self.login_admin()

        # Create published project with image upload
        res = self.client.post(
            '/api/website-projects/',
            {
                'title': 'Portfolio V2',
                'description': 'A full-stack Django portfolio application.',
                'technologies': 'Python, Django, JavaScript',
                'live_url': 'https://example.com',
                'github_url': 'https://github.com/muhammedajmalk',
                'is_published': 'true',
                'display_order': '1',
                'thumbnail_file': make_test_image('site.webp', fmt='WEBP'),
            },
            format='multipart',
        )
        self.assertEqual(res.status_code, 201)
        proj = res.json()
        proj_id = proj['id']
        self.assertTrue(proj['thumbnail'].startswith('/media/uploads/website_projects/'))
        self.assertEqual(proj['technologies'], ['Python', 'Django', 'JavaScript'])

        # Public sees published project
        pub_list = self.public_client.get('/api/website-projects/').json()
        self.assertEqual(pub_list['count'], 1)

        # Unpublish project -> hidden from public, visible to admin
        upd = self.client.patch(f'/api/website-projects/{proj_id}/', {'is_published': False}, format='json')
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(self.public_client.get('/api/website-projects/').json()['count'], 0)
        self.assertEqual(self.public_client.get(f'/api/website-projects/{proj_id}/').status_code, 404)
        self.assertEqual(self.client.get('/api/website-projects/?scope=admin').json()['count'], 1)

        # Delete removes DB row and uploaded file
        rel = proj['thumbnail'][len('/media/'):]
        disk_file = Path(self.temp_media) / rel
        self.assertTrue(disk_file.exists())
        self.assertEqual(self.client.delete(f'/api/website-projects/{proj_id}/').status_code, 200)
        self.assertFalse(disk_file.exists())

    def test_graphic_design_multi_upload_and_separation(self):
        self.login_admin()

        # Reject invalid/spoofed file
        fake = SimpleUploadedFile('evil.jpg', b'not an actual image', content_type='image/jpeg')
        bad_res = self.client.post(
            '/api/graphic-designs/',
            {'title': 'Bad Upload', 'category': 'Poster Design', 'cover_image_file': fake},
            format='multipart',
        )
        self.assertEqual(bad_res.status_code, 400)

        # Valid cover + 2 gallery posters
        res = self.client.post(
            '/api/graphic-designs/',
            {
                'title': 'Conclave Poster Series',
                'description': 'Official event posters designed in Photoshop & Illustrator.',
                'category': 'Poster Design',
                'is_published': 'true',
                'cover_image_file': make_test_image('cover.jpg', fmt='JPEG'),
                'gallery_images': [
                    make_test_image('poster1.png', fmt='PNG'),
                    make_test_image('poster2.webp', fmt='WEBP'),
                ],
            },
            format='multipart',
        )
        self.assertEqual(res.status_code, 201)
        design = res.json()
        self.assertEqual(len(design['gallery_images']), 2)
        self.assertEqual(design['image_count'], 3)

        # Completely separate from Website Development endpoint
        self.assertEqual(self.public_client.get('/api/website-projects/').json()['count'], 0)
        self.assertEqual(self.public_client.get('/api/graphic-designs/').json()['count'], 1)

        # Dashboard stats reflect exact counts
        stats = self.client.get('/api/admin/dashboard/').json()
        self.assertEqual(stats['total_graphic_designs'], 1)
        self.assertEqual(stats['total_uploaded_posters'], 3)
        self.assertEqual(stats['total_published_projects'], 1)
        self.assertGreaterEqual(len(stats['recent_activities']), 1)

        # Delete single gallery image
        img_id = design['gallery_images'][0]['id']
        del_img = self.client.delete(f"/api/graphic-designs/{design['id']}/images/{img_id}/")
        self.assertEqual(del_img.status_code, 200)
        self.assertEqual(GraphicDesignImage.objects.filter(design_id=design['id']).count(), 1)

    def test_admin_status_and_one_time_setup_flow(self):
        # When an admin already exists, status reports setup_required=False and setup is blocked (403)
        st = self.public_client.get('/api/admin/status/')
        self.assertEqual(st.status_code, 200)
        self.assertEqual(st.json()['authenticated'], False)
        self.assertEqual(st.json()['setup_required'], False)

        blocked = self.public_client.post(
            '/api/admin/setup/',
            {'username': 'hacker', 'password': 'Password#1234', 'full_name': 'Nope'},
            format='json',
        )
        self.assertEqual(blocked.status_code, 403)

        # Remove all admins -> setup_required becomes True and one-time setup succeeds (201)
        Admin.objects.all().delete()
        st_empty = self.public_client.get('/api/admin/status/')
        self.assertEqual(st_empty.status_code, 200)
        self.assertEqual(st_empty.json()['setup_required'], True)

        setup_res = self.public_client.post(
            '/api/admin/setup/',
            {
                'username': 'firstadmin',
                'email': 'ajmalkattichira543@gmail.com',
                'full_name': 'Muhammed Ajmal Kattichira',
                'password': 'StrongPassword#2026',
            },
            format='json',
        )
        self.assertEqual(setup_res.status_code, 201)
        self.assertIn('ajmal_admin_session', setup_res.cookies)

        # Authenticated status & dashboard storage_info work immediately
        authed_st = self.public_client.get('/api/admin/status/')
        self.assertEqual(authed_st.status_code, 200)
        self.assertEqual(authed_st.json()['authenticated'], True)
        self.assertEqual(authed_st.json()['setup_required'], False)

        dash = self.public_client.get('/api/admin/dashboard/')
        self.assertEqual(dash.status_code, 200)
        self.assertIn('storage_info', dash.json())
        self.assertIn('is_ephemeral_db', dash.json()['storage_info'])

        # Second setup attempt is locked out with 403
        blocked_again = self.public_client.post(
            '/api/admin/setup/',
            {'username': 'secondadmin', 'password': 'StrongPassword#2026'},
            format='json',
        )
        self.assertEqual(blocked_again.status_code, 403)

    def test_admin_panel_routes_and_vercel_wsgi_entrypoint(self):
        # Admin SPA and assets return 200 OK
        self.assertEqual(self.public_client.get('/admin').status_code, 200)
        self.assertEqual(self.public_client.get('/admin/').status_code, 200)
        self.assertEqual(self.public_client.get('/admin-assets/admin.css').status_code, 200)
        self.assertEqual(self.public_client.get('/admin-assets/admin.js').status_code, 200)

        # Vercel api/index.py exports callable app & application
        import api.index as vercel_entry
        self.assertTrue(callable(vercel_entry.app))
        self.assertTrue(callable(vercel_entry.application))

        # Vercel Blob & Supabase Storage URL detectors
        from portfolio.validators import is_cloud_media_url, is_supabase_storage_url, is_vercel_blob_url
        self.assertTrue(
            is_vercel_blob_url('https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/poster.png')
        )
        self.assertFalse(is_vercel_blob_url('http://abc123.public.blob.vercel-storage.com/uploads/poster.png'))
        self.assertFalse(is_vercel_blob_url('https://example.com/uploads/poster.png'))
        self.assertFalse(is_vercel_blob_url('/media/uploads/poster.png'))

        sb_url = 'https://wxycgwyykxpvzhnrwokl.supabase.co/storage/v1/object/public/portfolio-media/uploads/graphic_designs/gallery/poster.png'
        self.assertTrue(is_supabase_storage_url(sb_url))
        self.assertTrue(is_cloud_media_url(sb_url))
        self.assertFalse(is_supabase_storage_url('https://evil.example.com/storage/v1/object/public/portfolio-media/x.png'))

    def test_supabase_storage_upload_list_delete_and_storage_info(self):
        import json
        from unittest.mock import MagicMock, patch

        self.login_admin()

        class FakeResponse:
            def __init__(self, payload):
                self._raw = json.dumps(payload).encode('utf-8')

            def read(self):
                return self._raw

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(req, timeout=20):
            url = req.full_url
            method = req.get_method()
            if method == 'POST' and '/storage/v1/object/list/' in url:
                body = json.loads(req.data.decode('utf-8'))
                if body.get('prefix') == 'uploads/website_projects/':
                    return FakeResponse([
                        {
                            'id': 'obj-1',
                            'name': 'site-demo.png',
                            'updated_at': '2026-12-21T06:00:00Z',
                            'metadata': {'size': 2048},
                        }
                    ])
                return FakeResponse([])
            if method == 'POST' and '/storage/v1/object/portfolio-media/' in url:
                return FakeResponse({'Key': 'portfolio-media/uploads/website_projects/site.png'})
            if method == 'DELETE' and '/storage/v1/object/portfolio-media' in url:
                return FakeResponse([{'name': 'uploads/website_projects/site-demo.png'}])
            raise AssertionError(f'Unexpected HTTP call: {method} {url}')

        with override_settings(
            IS_VERCEL=True,
            IS_EPHEMERAL_DB=False,
            SUPABASE_URL='https://wxycgwyykxpvzhnrwokl.supabase.co',
            SUPABASE_SECRET_KEY='sb_secret_test_key',
            SUPABASE_STORAGE_BUCKET='portfolio-media',
            HAS_SUPABASE_STORAGE=True,
            HAS_PERSISTENT_MEDIA=True,
            MEDIA_STORAGE_PROVIDER='supabase_storage',
        ), patch('portfolio.validators.urllib.request.urlopen', side_effect=fake_urlopen):
            # 1. Dashboard reports permanent storage only when DB + Supabase Storage are both active
            dash = self.client.get('/api/admin/dashboard/').json()
            self.assertTrue(dash['storage_info']['is_permanent'])
            self.assertTrue(dash['storage_info']['has_supabase_storage'])
            self.assertEqual(dash['storage_info']['media_storage_provider'], 'supabase_storage')

            # 2. Uploading a website project stores public Supabase Storage URL
            res = self.client.post(
                '/api/website-projects/',
                {
                    'title': 'Supabase Persisted Site',
                    'description': 'Stored permanently in Supabase.',
                    'technologies': 'Django, Supabase',
                    'is_published': 'true',
                    'thumbnail_file': make_test_image('site.png', fmt='PNG'),
                },
                format='multipart',
            )
            self.assertEqual(res.status_code, 201)
            self.assertTrue(
                res.json()['thumbnail'].startswith(
                    'https://wxycgwyykxpvzhnrwokl.supabase.co/storage/v1/object/public/portfolio-media/uploads/website_projects/'
                )
            )

            # 3. Media Library lists Supabase Storage objects
            media = self.client.get('/api/admin/media/').json()
            self.assertEqual(media['storage'], 'supabase_storage')
            self.assertEqual(media['count'], 1)
            self.assertEqual(media['media'][0]['folder'], 'website_projects')

            # 4. Media Library can delete Supabase Storage objects
            del_res = self.client.delete(
                '/api/admin/media/',
                {'url': media['media'][0]['url']},
                format='json',
            )
            self.assertEqual(del_res.status_code, 200)

        # Verify temporary DB on Vercel always reports is_permanent=False
        with override_settings(
            IS_VERCEL=True,
            IS_EPHEMERAL_DB=True,
            HAS_SUPABASE_STORAGE=False,
            BLOB_READ_WRITE_TOKEN='',
        ):
            dash_temp = self.client.get('/api/admin/dashboard/').json()
            self.assertFalse(dash_temp['storage_info']['is_permanent'])

    def test_bulk_poster_upload_and_three_field_contact_api(self):
        # 1. Public 3-field contact inquiry works without email or message
        bad_phone = self.public_client.post(
            '/api/contact/',
            {'full_name': 'Ajmal Client', 'subject': 'New Website', 'contact_number': '123'},
            format='json',
        )
        self.assertEqual(bad_phone.status_code, 400)

        ok_inq = self.public_client.post(
            '/api/contact/',
            {'full_name': 'Ajmal Client', 'subject': 'Website Development', 'contact_number': '+91 9747380130'},
            format='json',
        )
        self.assertEqual(ok_inq.status_code, 201)
        inq_id = ok_inq.json()['inquiry']['id']

        # Unauthenticated admin inquiry access blocked
        self.assertEqual(self.public_client.get('/api/admin/inquiries/').status_code, 401)

        # Authenticated admin reads and deletes inquiry
        self.login_admin()
        inq_list = self.client.get('/api/admin/inquiries/')
        self.assertEqual(inq_list.status_code, 200)
        self.assertEqual(inq_list.json()['count'], 1)
        self.assertEqual(self.client.delete(f'/api/admin/inquiries/{inq_id}/').status_code, 200)

        # 2. Bulk multi-poster upload requires zero title/description/links
        bulk = self.client.post(
            '/api/graphic-designs/bulk-upload/',
            {
                'images': [
                    make_test_image('poster_a.png', fmt='PNG'),
                    make_test_image('poster_b.webp', fmt='WEBP'),
                ]
            },
            format='multipart',
        )
        self.assertEqual(bulk.status_code, 201)
        self.assertEqual(bulk.json()['count'], 2)

        # Reorder & delete work
        ids = [d['id'] for d in bulk.json()['designs']]
        reord = self.client.post(
            '/api/graphic-designs/reorder/',
            {'order': [{'id': ids[1], 'display_order': 1}, {'id': ids[0], 'display_order': 2}]},
            format='json',
        )
        self.assertEqual(reord.status_code, 200)
        self.assertEqual(self.client.delete(f'/api/graphic-designs/{ids[0]}/').status_code, 200)

    def test_seo_service_pages_jsonld_and_google_env_injection(self):
        import json
        import re

        pages = [
            '/',
            '/services/website-development/',
            '/services/graphic-design/',
            '/services/social-media-design/',
            '/services/ecommerce-development/',
        ]
        for url in pages:
            resp = self.public_client.get(url)
            self.assertEqual(resp.status_code, 200, f'Failed to load {url}')
            html = resp.content.decode('utf-8')
            blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
            self.assertGreaterEqual(len(blocks), 1, f'Missing JSON-LD on {url}')
            for blk in blocks:
                parsed = json.loads(blk)
                self.assertEqual(parsed.get('@context'), 'https://schema.org')
            # No fake verification or GA4 tags when env vars are unset
            self.assertNotIn('google-site-verification', html)
            self.assertNotIn('googletagmanager.com/gtag/js', html)

        # When env vars are configured, tags inject cleanly
        with override_settings(
            GOOGLE_SITE_VERIFICATION='test-gsc-token-xyz',
            GA4_MEASUREMENT_ID='G-TEST123456',
        ):
            resp = self.public_client.get('/')
            html = resp.content.decode('utf-8')
            self.assertIn('content="test-gsc-token-xyz"', html)
            self.assertIn('gtag/js?id=G-TEST123456', html)

    def test_direct_vercel_blob_upload_auth_registration_and_avif_support(self):
        import json
        from unittest.mock import patch

        # 1. Bundled @vercel/blob/client SDK & client image compressor are served from /admin-assets/
        sdk_res = self.public_client.get('/admin-assets/vercel-blob-client.js')
        self.assertEqual(sdk_res.status_code, 200)
        comp_res = self.public_client.get('/admin-assets/image-compressor.js')
        self.assertEqual(comp_res.status_code, 200)

        # 2. Unauthenticated requests to upload auth & blob registration are rejected (401)
        self.assertEqual(self.public_client.post('/api/admin/blob-upload-auth/', {}, format='json').status_code, 401)
        self.assertEqual(
            self.public_client.post(
                '/api/graphic-designs/register-blob/',
                {'url': 'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/a.png'},
                format='json',
            ).status_code,
            401,
        )

        self.login_admin()

        # 3. Local dev (without IS_VERCEL) returns local_direct mode without exposing any Blob token
        local_auth = self.client.post('/api/admin/blob-upload-auth/', {'folder': 'graphic_gallery'}, format='json')
        self.assertEqual(local_auth.status_code, 200)
        self.assertEqual(local_auth.json()['mode'], 'local_direct')
        self.assertIn('image/avif', local_auth.json()['allowed_mime_types'])

        # 4. Vercel production returns vercel_blob mode + HMAC grant token (never BLOB_READ_WRITE_TOKEN)
        fake_rw_token = 'vercel_blob_rw_secret_never_leak_999'
        with override_settings(
            IS_VERCEL=True,
            BLOB_READ_WRITE_TOKEN=fake_rw_token,
            MAX_BLOB_UPLOAD_MB=50,
            MAX_BLOB_UPLOAD_BYTES=50 * 1024 * 1024,
        ):
            blob_auth = self.client.post('/api/admin/blob-upload-auth/', {'folder': 'graphic_gallery'}, format='json')
            self.assertEqual(blob_auth.status_code, 200)
            payload = blob_auth.json()
            self.assertEqual(payload['mode'], 'vercel_blob')
            self.assertEqual(payload['handle_upload_url'], '/api/blob-upload')
            self.assertTrue(payload['grant_token'])
            self.assertNotIn(fake_rw_token, json.dumps(payload))

        # 5. Registering untrusted, path-traversed, wrong-folder, or oversized URLs fails (400)
        bad_urls = [
            'https://evil.example.com/uploads/graphic_designs/gallery/poster.png',
            'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/../evil.png',
            'https://abc123.public.blob.vercel-storage.com/uploads/website_projects/wrong-folder.png',
            'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/script.svg',
        ]
        for bad_url in bad_urls:
            bad = self.client.post('/api/graphic-designs/register-blob/', {'url': bad_url}, format='json')
            self.assertEqual(bad.status_code, 400, f'Expected 400 for {bad_url}')

        oversized = self.client.post(
            '/api/graphic-designs/register-blob/',
            {
                'url': 'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/huge.png',
                'size_bytes': 60 * 1024 * 1024,
            },
            format='json',
        )
        self.assertEqual(oversized.status_code, 400)

        # 6. Valid small + large (18 MB) Blob URLs register into DB & appear on public frontend API
        blob_url_large = 'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/large-poster-x1y2.avif'
        reg = self.client.post(
            '/api/graphic-designs/register-blob/',
            {
                'url': blob_url_large,
                'pathname': 'uploads/graphic_designs/gallery/large-poster-x1y2.avif',
                'title': 'Large Print Poster',
                'size_bytes': 18 * 1024 * 1024,
                'width': 3508,
                'height': 4961,
                'is_published': True,
            },
            format='json',
        )
        self.assertEqual(reg.status_code, 201)
        created_id = reg.json()['design']['id']
        self.assertEqual(reg.json()['design']['cover_image'], blob_url_large)

        pub = self.public_client.get('/api/graphic-designs/').json()
        self.assertEqual(pub['count'], 1)
        self.assertEqual(pub['designs'][0]['cover_image'], blob_url_large)

        # 7. Deleting the poster removes the DB record and calls Vercel Blob delete API
        class FakeDelResp:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        deleted_urls = []

        def fake_blob_delete(req, timeout=15):
            deleted_urls.append(json.loads(req.data.decode('utf-8')))
            return FakeDelResp()

        with override_settings(BLOB_READ_WRITE_TOKEN=fake_rw_token), patch(
            'portfolio.validators.urllib.request.urlopen', side_effect=fake_blob_delete
        ):
            del_res = self.client.delete(f'/api/graphic-designs/{created_id}/')
            self.assertEqual(del_res.status_code, 200)
            self.assertEqual(GraphicDesign.objects.count(), 0)
            self.assertEqual(deleted_urls, [{'urls': [blob_url_large]}])

        # 8. AVIF ISO-BMFF validation passes for valid AVIF header and rejects spoofed bytes
        valid_avif = SimpleUploadedFile(
            'poster.avif',
            b'\x00\x00\x00\x1cftypavif\x00\x00\x00\x00avifmif1miaf',
            content_type='image/avif',
        )
        ok_avif = self.client.post(
            '/api/graphic-designs/bulk-upload/',
            {'images': [valid_avif]},
            format='multipart',
        )
        self.assertEqual(ok_avif.status_code, 201)

        bad_avif = SimpleUploadedFile('fake.avif', b'not an avif file at all', content_type='image/avif')
        fail_avif = self.client.post(
            '/api/graphic-designs/bulk-upload/',
            {'images': [bad_avif]},
            format='multipart',
        )
        self.assertEqual(fail_avif.status_code, 400)

    def test_automatic_poster_seo_dynamic_sitemap_and_gsc_verification(self):
        import json
        import re
        import xml.etree.ElementTree as ET

        self.login_admin()

        # 1. Upload a poster with ALL optional SEO fields omitted -> auto-defaults + dimensions generated
        auto_up = self.client.post(
            '/api/graphic-designs/bulk-upload/',
            {'images': [make_test_image('ramadan_offer_2026.png', fmt='PNG', size=(1080, 1350))]},
            format='multipart',
        )
        self.assertEqual(auto_up.status_code, 201)
        auto_poster = auto_up.json()['designs'][0]
        self.assertTrue(auto_poster['slug'])
        self.assertIn('Ramadan Offer 2026', auto_poster['title'])
        self.assertEqual(auto_poster['category'], 'Poster Design')
        self.assertIn('Ajmal Kattichira', auto_poster['alt_text'])
        self.assertIn('ZYNEX Advertising', auto_poster['seo_description'])
        self.assertEqual(auto_poster['image_width'], 1080)
        self.assertEqual(auto_poster['image_height'], 1350)

        # 2. Register a direct Vercel Blob poster with custom SEO metadata
        blob_url = 'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/nilambur-expo-poster.webp'
        custom_up = self.client.post(
            '/api/graphic-designs/register-blob/',
            {
                'url': blob_url,
                'pathname': 'uploads/graphic_designs/gallery/nilambur-expo-poster.webp',
                'title': 'Nilambur Business Expo Poster',
                'category': 'Event Poster',
                'alt_text': 'Nilambur Business Expo 2026 official promotional poster design',
                'seo_description': 'Promotional event poster crafted for Nilambur Business Expo 2026 by Ajmal Kattichira.',
                'width': 1200,
                'height': 1500,
                'is_published': True,
            },
            format='json',
        )
        self.assertEqual(custom_up.status_code, 201)
        custom_poster = custom_up.json()['design']
        self.assertEqual(custom_poster['slug'], 'nilambur-business-expo-poster')
        self.assertEqual(custom_poster['category'], 'Event Poster')

        # 3. Public Graphic Design Gallery (/posters/) renders crawlable HTML + JSON-LD + lazy loading
        gal_res = self.public_client.get('/posters/')
        self.assertEqual(gal_res.status_code, 200)
        gal_html = gal_res.content.decode('utf-8')
        self.assertIn('https://ajmalkattichira.in/posters/', gal_html)
        self.assertIn(custom_poster['alt_text'], gal_html)
        self.assertIn('loading="lazy"', gal_html)
        self.assertIn('ImageGallery', gal_html)

        # 4. Individual Poster SEO Page (/posters/<slug>/) renders OG image + ImageObject JSON-LD
        det_res = self.public_client.get(f"/posters/{custom_poster['slug']}/")
        self.assertEqual(det_res.status_code, 200)
        det_html = det_res.content.decode('utf-8')
        self.assertIn(f'property="og:image" content="{blob_url}"', det_html)
        self.assertIn('property="og:image:width" content="1200"', det_html)
        self.assertIn('property="og:image:height" content="1500"', det_html)
        self.assertIn('ImageObject', det_html)
        blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', det_html, re.S)
        self.assertGreaterEqual(len(blocks), 1)
        json.loads(blocks[0])

        # 5. Dynamic /sitemap.xml parses cleanly as XML + Google Image Sitemap and includes both posters
        sm_res = self.public_client.get('/sitemap.xml')
        self.assertEqual(sm_res.status_code, 200)
        self.assertIn('application/xml', sm_res['Content-Type'])
        sm_xml = sm_res.content.decode('utf-8')
        root = ET.fromstring(sm_xml)
        ns = {
            'sm': 'http://www.sitemaps.org/schemas/sitemap/0.9',
            'img': 'http://www.google.com/schemas/sitemap-image/1.1',
        }
        locs = [el.text for el in root.findall('sm:url/sm:loc', ns)]
        img_locs = [el.text for el in root.findall('sm:url/img:image/img:loc', ns)]
        self.assertIn('https://ajmalkattichira.in/', locs)
        self.assertIn('https://ajmalkattichira.in/posters/', locs)
        self.assertIn('https://ajmalkattichira.in/services/graphic-design/', locs)
        self.assertIn(f"https://ajmalkattichira.in/posters/{custom_poster['slug']}/", locs)
        self.assertIn(blob_url, img_locs)

        # 6. Unpublishing removes poster from /sitemap.xml and returns 404 on public detail URL
        unpub = self.client.patch(
            f"/api/graphic-designs/{custom_poster['id']}/",
            {'is_published': False},
            format='json',
        )
        self.assertEqual(unpub.status_code, 200)
        self.assertEqual(self.public_client.get(f"/posters/{custom_poster['slug']}/").status_code, 404)
        sm_after = self.public_client.get('/sitemap.xml').content.decode('utf-8')
        self.assertNotIn(f"/posters/{custom_poster['slug']}/", sm_after)

        # 7. robots.txt allows public pages + posters and blocks admin routes
        rob_res = self.public_client.get('/robots.txt')
        self.assertEqual(rob_res.status_code, 200)
        rob_txt = b''.join(rob_res.streaming_content).decode('utf-8')
        rob_res.close()
        self.assertIn('Allow: /posters/', rob_txt)
        self.assertIn('Disallow: /admin/', rob_txt)
        self.assertIn('Sitemap: https://ajmalkattichira.in/sitemap.xml', rob_txt)

        # 8. Admin Site Settings GSC verification accepts pasted meta tag, sanitizes token, and injects cleanly
        gsc_save = self.client.put(
            '/api/site-settings/',
            {'google_site_verification': '<meta name="google-site-verification" content="realGscToken_987">'},
            format='json',
        )
        self.assertEqual(gsc_save.status_code, 200)
        self.assertEqual(gsc_save.json()['google_site_verification'], 'realGscToken_987')

        gal_with_gsc = self.public_client.get('/posters/').content.decode('utf-8')
        self.assertIn('name="google-site-verification" content="realGscToken_987"', gal_with_gsc)

    def test_django_native_blob_upload_endpoint_works_on_localhost_and_prod(self):
        import json

        fake_rw_token = 'vercel_blob_rw_storeTest123_supersecretpayloadkey999'

        # 1. Even with IS_VERCEL=False (localhost:8001), setting BLOB_READ_WRITE_TOKEN activates direct vercel_blob mode
        self.login_admin()
        with override_settings(
            IS_VERCEL=False,
            BLOB_READ_WRITE_TOKEN=fake_rw_token,
            MAX_BLOB_UPLOAD_MB=50,
            MAX_BLOB_UPLOAD_BYTES=50 * 1024 * 1024,
        ):
            auth_res = self.client.post('/api/admin/blob-upload-auth/', {'folder': 'graphic_gallery'}, format='json')
            self.assertEqual(auth_res.status_code, 200)
            auth_data = auth_res.json()
            self.assertEqual(auth_data['mode'], 'vercel_blob')
            self.assertEqual(auth_data['handle_upload_url'], '/api/blob-upload')
            grant = auth_data['grant_token']
            self.assertNotIn(fake_rw_token, json.dumps(auth_data))

            # Unauthenticated /api/blob-upload rejected (401)
            unauth = self.public_client.post(
                '/api/blob-upload',
                {
                    'type': 'blob.generate-client-token',
                    'payload': {
                        'pathname': 'uploads/graphic_designs/gallery/poster-large.png',
                        'multipart': True,
                        'clientPayload': json.dumps({'fileSize': 8 * 1024 * 1024, 'contentType': 'image/png'}),
                    },
                },
                format='json',
            )
            self.assertEqual(unauth.status_code, 401)

            # Authenticated via grant header generates a valid vercel_blob_client_<storeId>_... token for >4.5 MB poster
            ok_tok = self.public_client.post(
                '/api/blob-upload',
                {
                    'type': 'blob.generate-client-token',
                    'payload': {
                        'pathname': 'uploads/graphic_designs/gallery/poster-8mb.png',
                        'multipart': True,
                        'clientPayload': json.dumps({'fileSize': 8 * 1024 * 1024, 'contentType': 'image/png'}),
                    },
                },
                format='json',
                HTTP_X_ADMIN_UPLOAD_GRANT=grant,
            )
            self.assertEqual(ok_tok.status_code, 200)
            tok_data = ok_tok.json()
            self.assertEqual(tok_data['type'], 'blob.generate-client-token')
            self.assertTrue(tok_data['clientToken'].startswith('vercel_blob_client_storeTest123_'))
            self.assertNotIn(fake_rw_token, json.dumps(tok_data))

            # Path traversal and >50 MB rejected (400)
            bad_path = self.public_client.post(
                '/api/blob-upload',
                {
                    'type': 'blob.generate-client-token',
                    'payload': {
                        'pathname': 'uploads/graphic_designs/gallery/../escape.png',
                        'multipart': False,
                        'clientPayload': None,
                    },
                },
                format='json',
                HTTP_X_ADMIN_UPLOAD_GRANT=grant,
            )
            self.assertEqual(bad_path.status_code, 400)

            too_big = self.public_client.post(
                '/api/blob-upload',
                {
                    'type': 'blob.generate-client-token',
                    'payload': {
                        'pathname': 'uploads/graphic_designs/gallery/huge.png',
                        'multipart': True,
                        'clientPayload': json.dumps({'fileSize': 60 * 1024 * 1024, 'contentType': 'image/png'}),
                    },
                },
                format='json',
                HTTP_X_ADMIN_UPLOAD_GRANT=grant,
            )
            self.assertEqual(too_big.status_code, 400)

        # 2. On Vercel without BLOB_READ_WRITE_TOKEN, reports misconfigured instead of 413-prone proxy
        with override_settings(IS_VERCEL=True, BLOB_READ_WRITE_TOKEN=''):
            misc = self.client.post('/api/admin/blob-upload-auth/', {'folder': 'graphic_gallery'}, format='json')
            self.assertEqual(misc.status_code, 200)
            self.assertEqual(misc.json()['mode'], 'misconfigured')

    def test_health_endpoint_postgres_option_sanitization_and_ephemeral_write_guard(self):
        import dj_database_url
        from backend.settings import _ALLOWED_LIBPQ_OPTIONS

        # 1. /api/health/ confirms live DB connection and all 8 required portfolio tables + SEO columns
        health = self.public_client.get('/api/health/')
        self.assertEqual(health.status_code, 200)
        hdata = health.json()
        self.assertTrue(hdata['database_connected'])
        self.assertTrue(hdata['tables_ready'])
        self.assertTrue(hdata['seo_columns_ready'])
        self.assertEqual(hdata['missing_tables'], [])

        # 2. Supabase/Prisma pooler query params & unescaped special chars in passwords normalize cleanly
        from backend.settings import _normalize_database_url

        norm_special, err_special = _normalize_database_url(
            "DATABASE_URL=postgresql://postgres.ref:P@ss#Word[1]!@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?pgbouncer=true&supa=base-pooler.x&sslmode=require"
        )
        self.assertEqual(err_special, '')
        parsed = dj_database_url.parse(norm_special, ssl_require=True)
        self.assertEqual(parsed['HOST'], 'aws-0-ap-south-1.pooler.supabase.com')
        self.assertEqual(parsed['PORT'], 6543)
        self.assertEqual(parsed['PASSWORD'], 'P@ss#Word[1]!')
        clean_opts = {k: v for k, v in (parsed.get('OPTIONS') or {}).items() if k in _ALLOWED_LIBPQ_OPTIONS}
        self.assertEqual(clean_opts, {'sslmode': 'require'})

        # Literal placeholder is flagged clearly
        _, err_placeholder = _normalize_database_url(
            'postgresql://postgres.ref:[YOUR-PASSWORD]@aws-0-ap-south-1.pooler.supabase.com:6543/postgres'
        )
        self.assertIn('[YOUR-PASSWORD]', err_placeholder)

        # 3. On Vercel without DATABASE_URL (IS_EPHEMERAL_DB=True), writes refuse temporary /tmp storage (503)
        self.login_admin()
        with override_settings(IS_VERCEL=True, IS_EPHEMERAL_DB=True):
            blocked_poster = self.client.post(
                '/api/graphic-designs/register-blob/',
                {
                    'url': 'https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/x.webp',
                    'title': 'Blocked Ephemeral Poster',
                },
                format='json',
            )
            self.assertEqual(blocked_poster.status_code, 503)

            blocked_site = self.client.post(
                '/api/website-projects/',
                {'title': 'Blocked Site', 'description': 'Should refuse ephemeral /tmp storage.'},
                format='json',
            )
            self.assertEqual(blocked_site.status_code, 503)

    def test_bootstrap_rollback_connection_reset_and_atomic_false_migration(self):
        import importlib
        from unittest.mock import patch
        from django.db import connection
        import portfolio.bootstrap as boot

        # 1. Migration 0003 must have atomic = False for PostgreSQL DDL+DML compatibility
        m0003 = importlib.import_module('portfolio.migrations.0003_graphicdesign_seo_fields')
        self.assertIs(m0003.Migration.atomic, False)

        # 2. reset_db_connection() recovers cleanly when connection is marked needs_rollback or unusable
        with patch.object(connection, 'is_usable', return_value=False), \
             patch.object(connection, 'rollback') as mock_rb, \
             patch.object(connection, 'close') as mock_close:
            # Simulate an active underlying connection object
            orig_conn = connection.connection
            if orig_conn is None:
                connection.ensure_connection()
            boot.reset_db_connection(force_close=False)
            self.assertTrue(mock_rb.called)
            self.assertTrue(mock_close.called)

        # 3. Bootstrap error preserves original SQL exception & never leaves /api/health/ broken
        prev_boot = boot._BOOTSTRAPPED
        prev_err = boot._BOOTSTRAP_ERROR
        try:
            boot._BOOTSTRAPPED = False
            boot._BOOTSTRAP_ERROR = None
            with patch.object(boot, '_needs_schema_sync', side_effect=RuntimeError('simulated root DDL failure')):
                ok = boot.ensure_serverless_ready(raise_on_error=False)
                self.assertFalse(ok)
                err = boot.get_bootstrap_error()
                self.assertIsNotNone(err)
                self.assertIn('simulated root DDL failure', err['detail'])
                self.assertEqual(err['error_type'], 'RuntimeError')

            # Health endpoint still connects cleanly on a fresh connection and surfaces bootstrap_error
            health = self.public_client.get('/api/health/')
            self.assertEqual(health.status_code, 200)
            hdata = health.json()
            self.assertTrue(hdata['database_connected'])
            self.assertIn('simulated root DDL failure', hdata['bootstrap_error']['detail'])
        finally:
            boot._BOOTSTRAPPED = prev_boot
            boot._BOOTSTRAP_ERROR = prev_err
