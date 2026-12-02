"""Reuse Seafile authentication; keep component server traffic private."""
import json
from urllib.parse import unquote, urlsplit, urlunsplit


def private_component_url(url, public_url, backends):
    """Map only this application's exact origin and component prefix."""
    source, public = urlsplit(url), urlsplit(public_url)
    if (source.scheme.lower(), source.netloc.lower()) != (public.scheme.lower(), public.netloc.lower()):
        return url, None
    for prefix, backend in backends.items():
        if not source.path.startswith(prefix + '/'):
            continue
        suffix = source.path[len(prefix):]
        decoded = suffix
        for _ in range(3):
            decoded = unquote(decoded)
        if ('\\' in decoded or '\x00' in decoded or decoded.startswith('//')
                or any(part in ('.', '..') for part in decoded.split('/'))):
            raise ValueError('非法组件内部路径')
        target = urlsplit(backend)
        return urlunsplit((target.scheme, target.netloc, suffix, source.query, '')), prefix
    return url, None


class ComponentRequests:
    """Module-local facade: never change the global requests module."""
    def __getattr__(self, name):
        import requests
        original = getattr(requests, name)
        if name not in ('get', 'post', 'put', 'patch', 'delete', 'head', 'options'):
            return original

        def send(url, *args, **kwargs):
            from django.conf import settings
            target, prefix = private_component_url(url, settings.SERVICE_URL, settings.LAZY_COMPONENT_BACKENDS)
            if prefix:
                kwargs.setdefault('timeout', 60)
                if prefix == '/onlyofficeds':
                    public = urlsplit(settings.SERVICE_URL)
                    headers = dict(kwargs.get('headers') or {})
                    headers['X-Forwarded-Host'] = public.netloc + '/onlyofficeds'
                    headers['X-Forwarded-Proto'] = public.scheme
                    kwargs['headers'] = headers
            return original(target, *args, **kwargs)
        return send


component_requests = ComponentRequests()


def auth_view(request):
    """A real view, so password/MFA/session middleware runs before it."""
    from django.http import HttpResponse
    from seahub.api2.authentication import TokenAuthentication
    from rest_framework.exceptions import APIException

    allowed = request.method in ('GET', 'HEAD') and getattr(request.user, 'is_authenticated', False) and request.user.is_active
    if not allowed and request.method in ('GET', 'HEAD'):
        # A component's Authorization JWT must not override a valid browser session.
        try:
            authenticated = TokenAuthentication().authenticate(request)
            allowed = bool(authenticated and authenticated[0].is_active)
        except APIException:
            allowed = False
    response = HttpResponse(status=204 if allowed else 401)
    response['Cache-Control'] = 'no-store'
    response['Vary'] = 'Cookie, Authorization'
    return response


def verify_office_callback(token, body, secret):
    import jwt
    if not isinstance(body, dict) or not isinstance(token, str) or not token or not secret:
        return False
    try:
        signed = jwt.decode(token, secret, algorithms=['HS256'])
    except (jwt.PyJWTError, ValueError, TypeError):
        return False
    # The request signature must cover the actual callback body, not just be a
    # valid editor-configuration token signed with the same shared secret.
    expected = signed.get('payload')
    actual = {key: value for key, value in body.items() if key != 'token'}
    return (isinstance(expected, dict) and expected == actual
            and isinstance(actual.get('key'), str)
            and type(actual.get('status')) is int)


class OfficeCallbackSignatureMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.path_info.rstrip('/') != '/onlyoffice/editor-callback':
            return None
        from django.conf import settings
        from django.http import JsonResponse
        if request.method != 'POST':
            return JsonResponse({'error': 1}, status=405)
        try:
            body = json.loads(request.body)
            header = request.headers.get('Authorization', '').split()
            token = header[1] if len(header) == 2 and header[0].lower() == 'bearer' else ''
            if not token and isinstance(body, dict):
                token = body.get('token', '')
            allowed = verify_office_callback(token, body, settings.ONLYOFFICE_JWT_SECRET)
        except (ValueError, TypeError, UnicodeError):
            allowed = False
        if not allowed:
            return JsonResponse({'error': 1}, status=401)
        return None
