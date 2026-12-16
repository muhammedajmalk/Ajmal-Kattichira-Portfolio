from django.conf import settings
from django.http import HttpResponse


class SimpleCORSMiddleware:
    """Allows configured frontend origins (local & production) to access APIs."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        origin = request.headers.get('Origin', '')
        allowed = getattr(settings, 'CORS_ALLOWED_ORIGINS', [])
        is_allowed = origin in allowed

        if request.method == 'OPTIONS' and request.path.startswith('/api/'):
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)

        if is_allowed and request.path.startswith('/api/'):
            response['Access-Control-Allow-Origin'] = origin
            response['Access-Control-Allow-Credentials'] = 'true'
            response['Access-Control-Allow-Methods'] = 'GET, POST, PUT, PATCH, DELETE, OPTIONS'
            response['Access-Control-Allow-Headers'] = 'Content-Type, Authorization, X-CSRFToken'
            response['Vary'] = 'Origin'

        return response
