import logging
import uuid

from django.conf import settings

from . import tracking

log = logging.getLogger("analytics")

TWO_YEARS = 60 * 60 * 24 * 730


class AnalyticsMiddleware:
    """Identifies the visitor (first-party cookies), exposes the request info to signals, and
    records storefront page views after they are rendered. Never breaks a request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            info = tracking.build_info(request)
            info["pv_token"] = uuid.uuid4().hex
        except Exception:
            log.exception("analytics: could not read request")
            return self.get_response(request)
        request.analytics = info
        try:
            from . import shares
            shares.on_request(request, info)        # ?sh=<token>: a shared link was opened
        except Exception:
            log.exception("analytics: shared link not recorded")
        token = tracking.current.set(info)
        try:
            response = self.get_response(request)
            try:
                pv = tracking.track_page(request, response, info)
            except Exception:
                log.exception("analytics: page view not recorded")
                pv = None
            if pv is not None or info.get("session_obj") is not None:
                secure = not settings.DEBUG
                response.set_cookie(tracking.VISITOR_COOKIE, info["visitor_id"], max_age=TWO_YEARS,
                                    samesite="Lax", secure=secure, httponly=True)
                response.set_cookie(tracking.SESSION_COOKIE, info["session_id"], max_age=60 * 60 * 4,
                                    samesite="Lax", secure=secure, httponly=True)
            if info.get("share_cookie"):
                from . import shares
                response.set_cookie(shares.COOKIE, info["share_cookie"], max_age=shares.COOKIE_AGE,
                                    samesite="Lax", secure=not settings.DEBUG, httponly=True)
            return response
        finally:
            tracking.current.reset(token)


def context(request):
    """Template context: the token the page sends back with its time on page, and whether
    signed-out visitors may use the cart (guest checkout)."""
    info = getattr(request, "analytics", None)
    try:
        from Web.guest import enabled
        guest_on = enabled()
    except Exception:
        guest_on = False
    return {"analytics_pv": info.get("pv_token", "") if info else "", "guest_checkout_on": guest_on}
