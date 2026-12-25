from django.core.management.base import BaseCommand

from portfolio.models import ActivityLog, GraphicDesign, SiteSettings, WebsiteProject


class Command(BaseCommand):
    help = 'Seed initial portfolio data (Website Development project, Graphic Design showcase, and SiteSettings).'

    def handle(self, *args, **options):
        # 1. Seed SiteSettings
        settings_obj = SiteSettings.get_solo()
        self.stdout.write(self.style.SUCCESS(f'SiteSettings ready: {settings_obj.site_name}'))

        # 2. Seed initial Website Development project (preserves existing portfolio showcase)
        if not WebsiteProject.objects.exists():
            anwar = WebsiteProject.objects.create(
                title='Anwar Alumni Conclave 2026',
                description=(
                    'Anwar Alumni Conclave 2026 is a digital platform designed to simplify alumni '
                    'registration and event management. It provides a streamlined registration '
                    'experience, digital QR tickets, WhatsApp integration, and an efficient '
                    'event-day check-in system.'
                ),
                technologies=['Frontend', 'WhatsApp Integration', 'QR Code'],
                features=[
                    'Online Alumni Registration',
                    'QR-Based Digital Tickets',
                    'QR Ticket Verification',
                    'Event Check-in System',
                    'Real-Time Attendance Tracking',
                    'WhatsApp Integration',
                    'Alumni Database Management',
                    'Admin Dashboard',
                    'Batch-Wise Registration Management',
                    'Registration Reports',
                    'Excel Export',
                    'Responsive Design',
                    'Cloud Deployment',
                ],
                thumbnail='/assets/anwar_alumni_conclave.webp',
                live_url='https://anwar-alumni-conclave.vercel.app/',
                github_url='https://github.com/muhammedajmalk',
                is_published=True,
                display_order=1,
            )
            ActivityLog.objects.create(
                action='seeded',
                entity_type='website_project',
                entity_title=anwar.title,
                details='Seeded initial Website Development project',
            )
            self.stdout.write(self.style.SUCCESS(f'Seeded WebsiteProject: {anwar.title}'))
        else:
            self.stdout.write('WebsiteProject records already exist — skipping seed.')

        # 3. Seed an initial Graphic Design entry (uses existing portfolio graphic banner)
        if not GraphicDesign.objects.exists():
            brand_card = GraphicDesign.objects.create(
                title='Creative Portfolio Brand Banner',
                description=(
                    'Custom dark-blue and gold typographic brand banner crafted for Ajmal Kattichira\'s '
                    'official portfolio, highlighting Graphic Design and Web Development services.'
                ),
                category='Branding & Poster Design',
                cover_image='/assets/og-image.jpg',
                is_published=True,
                display_order=1,
            )
            ActivityLog.objects.create(
                action='seeded',
                entity_type='graphic_design',
                entity_title=brand_card.title,
                details='Seeded initial Graphic Design showcase entry',
            )
            self.stdout.write(self.style.SUCCESS(f'Seeded GraphicDesign: {brand_card.title}'))
        else:
            self.stdout.write('GraphicDesign records already exist — skipping seed.')
