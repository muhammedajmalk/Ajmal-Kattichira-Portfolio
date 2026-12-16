import getpass
import os

from django.core.management.base import BaseCommand, CommandError

from portfolio.models import ActivityLog, Admin


class Command(BaseCommand):
    help = 'Create or update a Portfolio Admin account securely from .env or interactive input.'

    def add_arguments(self, parser):
        parser.add_argument('--username', type=str, help='Admin username (defaults to ADMIN_INIT_USERNAME)')
        parser.add_argument('--email', type=str, help='Admin email (defaults to ADMIN_INIT_EMAIL)')
        parser.add_argument('--name', type=str, help='Admin full name (defaults to ADMIN_INIT_NAME)')
        parser.add_argument('--password', type=str, help='Admin password (defaults to ADMIN_INIT_PASSWORD)')
        parser.add_argument('--non-interactive', action='store_true', help='Use environment/flag values without prompting')

    def handle(self, *args, **options):
        username = (options.get('username') or os.environ.get('ADMIN_INIT_USERNAME') or '').strip()
        email = (options.get('email') or os.environ.get('ADMIN_INIT_EMAIL') or '').strip()
        full_name = (options.get('name') or os.environ.get('ADMIN_INIT_NAME') or 'Muhammed Ajmal Kattichira').strip()
        password = options.get('password') or os.environ.get('ADMIN_INIT_PASSWORD') or ''
        non_interactive = options.get('non_interactive', False)

        if not username:
            if non_interactive:
                raise CommandError('ADMIN_INIT_USERNAME or --username is required in non-interactive mode.')
            username = input('Admin username: ').strip()

        if not password:
            if non_interactive:
                raise CommandError('ADMIN_INIT_PASSWORD or --password is required in non-interactive mode.')
            password = getpass.getpass('Admin password (min 8 chars): ')
            confirm = getpass.getpass('Confirm password: ')
            if password != confirm:
                raise CommandError('Passwords do not match.')

        if len(password) < 8:
            raise CommandError('Password must be at least 8 characters long.')

        admin, created = Admin.objects.get_or_create(
            username=username,
            defaults={
                'email': email,
                'full_name': full_name,
                'is_active': True,
            },
        )
        admin.email = email or admin.email
        admin.full_name = full_name or admin.full_name
        admin.is_active = True
        admin.set_password(password)
        admin.save()

        action = 'created' if created else 'updated'
        ActivityLog.objects.create(
            admin=admin,
            action=action,
            entity_type='auth',
            entity_title=admin.username,
            details=f'Admin account {action} via CLI setup',
        )
        self.stdout.write(
            self.style.SUCCESS(f'Admin account "{admin.username}" {action} successfully.')
        )
