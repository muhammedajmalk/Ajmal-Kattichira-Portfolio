from django.conf import settings
from rest_framework import authentication, exceptions, permissions

from .models import Admin, AdminSession


def extract_session_token(request) -> str:
    """Extract admin session token from HttpOnly cookie or Authorization Bearer header."""
    cookie_name = getattr(settings, 'ADMIN_SESSION_COOKIE_NAME', 'ajmal_admin_session')
    token = request.COOKIES.get(cookie_name, '').strip()
    if token:
        return token
    auth_header = request.headers.get('Authorization', '').strip()
    if auth_header.lower().startswith('bearer '):
        return auth_header[7:].strip()
    return ''


class AdminSessionAuthentication(authentication.BaseAuthentication):
    """Authenticates portfolio Admin requests using server-side AdminSession tokens."""

    def authenticate(self, request):
        token = extract_session_token(request)
        if not token:
            return None

        session = (
            AdminSession.objects.select_related('admin')
            .filter(token=token)
            .first()
        )
        if not session:
            return None

        if session.is_expired or not session.admin.is_active:
            session.delete()
            return None

        return (session.admin, session)

    def authenticate_header(self, request):
        return 'Bearer'


class IsPortfolioAdmin(permissions.BasePermission):
    """Allows access strictly to authenticated Portfolio Admin accounts."""

    message = 'Admin authentication required.'

    def has_permission(self, request, view):
        return isinstance(request.user, Admin) and request.user.is_active
