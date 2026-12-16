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

        # Vercel Blob URL detector validates only *.blob.vercel-storage.com HTTPS URLs
        from portfolio.validators import is_vercel_blob_url
        self.assertTrue(
            is_vercel_blob_url('https://abc123.public.blob.vercel-storage.com/uploads/graphic_designs/gallery/poster.png')
        )
        self.assertFalse(is_vercel_blob_url('http://abc123.public.blob.vercel-storage.com/uploads/poster.png'))
        self.assertFalse(is_vercel_blob_url('https://example.com/uploads/poster.png'))
        self.assertFalse(is_vercel_blob_url('/media/uploads/poster.png'))
