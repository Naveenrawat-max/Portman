"""`/healthz`: keeps the web service awake without touching the database, sessions or storage.

It is answered by the first middleware, so there is no SSL redirect or Host check either:
the body is a constant and nothing is read from the request but its path and method.
"""
import time
from contextvars import ContextVar

from django.http import HttpResponse

PATH = '/healthz'
_STARTED = time.monotonic()
_closing_health_response = ContextVar('closing_health_response', default=False)


def is_health_request():
    """True inside the `request_finished` signal of a /healthz response."""
    return _closing_health_response.get()


class HealthResponse(HttpResponse):
    # `request_finished` is sent from close() and says nothing about the request, so mark it here.
    def close(self):
        marker = _closing_health_response.set(True)
        try:
            super().close()
        finally:
            _closing_health_response.reset(marker)


class HealthCheckMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info != PATH:
            return self.get_response(request)
        allowed = request.method in ('GET', 'HEAD')
        response = HealthResponse(b'ok' if allowed else b'', status=200 if allowed else 405,
                                  content_type='text/plain; charset=utf-8')
        response['Cache-Control'] = 'no-store'
        # Shows from outside whether the process has been running all along, or slept and restarted.
        response['X-Uptime-Seconds'] = str(int(time.monotonic() - _STARTED))
        response['X-Content-Type-Options'] = 'nosniff'
        if not allowed:
            response['Allow'] = 'GET, HEAD'
        return response
