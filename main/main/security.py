"""Additional response security headers for the production storefront."""
import os

from django.conf import settings


class AdditionalSecurityHeadersMiddleware:
    """Add safe, report-only CSP and browser capability restrictions.

    CSP stays in report-only mode until all inline scripts and third-party
    assets have been inventoried; this avoids breaking checkout unexpectedly.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not settings.DEBUG:
            response.setdefault(
                "Content-Security-Policy-Report-Only",
                os.environ.get(
                    "CONTENT_SECURITY_POLICY_REPORT_ONLY",
                    "default-src 'self'; base-uri 'self'; object-src 'none'; "
                    "frame-ancestors 'self'; form-action 'self'; "
                    "script-src 'self' 'unsafe-inline' https:; "
                    "style-src 'self' 'unsafe-inline' https:; "
                    "img-src 'self' data: blob: https:; "
                    "font-src 'self' data: https:; "
                    "connect-src 'self' https:; frame-src 'self' https:",
                ),
            )
            response.setdefault(
                "Permissions-Policy",
                "camera=(), microphone=(), geolocation=(), payment=()",
            )
            response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response
