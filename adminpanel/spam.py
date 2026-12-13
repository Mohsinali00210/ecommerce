"""Spam protection for public forms: Cloudflare Turnstile + a hidden "honeypot" field.

Admin > Settings > Spam protection holds the keys and the forms to protect.

Server side, call `check(request, "<form key>")` before saving anything; it returns an error
message (str) when the request should be refused, or None when it may go ahead.

Browser side, put `{% turnstile "<form key>" %}` (storefront_tags) inside the form. Classic forms
send the token as the hidden `cf-turnstile-response` field; fetch()/AJAX calls get it in the
`X-Turnstile-Token` header automatically (static/js/sz-turnstile.js).
"""
import json
import logging

import requests

log = logging.getLogger("security")

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TOKEN_FIELD = "cf-turnstile-response"
TOKEN_HEADER = "HTTP_X_TURNSTILE_TOKEN"
HONEYPOT_FIELD = "website"          # hidden from people, bots fill it in
TIME_FIELD = "sz_t"                 # signed "form shown at" time; answers faster than MIN_SECONDS are bots
MIN_SECONDS = 3
TIME_SALT = "shanzee.form-time"

# key -> label shown in the admin
FORMS = {
    "signup": "Create account",
    "contact": "Contact / support ticket",
    "newsletter": "Newsletter sign-up",
    "guest_checkout": "Guest checkout (place order without an account)",
    "review": "Product review",
    "question": "Product question",
    "track_verify": "Track order: verify with phone number",
}

FAILED = "Please confirm you're not a robot and try again."


def _settings():
    from .models import StoreSettings
    return StoreSettings.get()


def _token(request):
    token = request.POST.get(TOKEN_FIELD) if request.method == "POST" else ""
    if not token:
        token = request.META.get(TOKEN_HEADER, "")
    if not token and request.content_type == "application/json":
        try:
            body = json.loads(request.body or b"{}")
            if isinstance(body, dict):
                token = body.get(TOKEN_FIELD) or body.get("turnstile_token") or ""
        except (ValueError, UnicodeDecodeError):
            token = ""
    return (token or "").strip()[:2048]


def form_time_token():
    """Value for the hidden sz_t field (signed, so it can't be faked)."""
    import time

    from django.core import signing
    return signing.dumps(int(time.time()), salt=TIME_SALT, compress=False)


def too_fast(request):
    """True when the form came back sooner than a person could fill it in. Only checked when the
    form carried the field (all forms with {% turnstile %}); a forged value counts as too fast."""
    import time

    from django.core import signing
    value = request.POST.get(TIME_FIELD) if request.method == "POST" else None
    if not value:
        return False
    try:
        shown = int(signing.loads(value, salt=TIME_SALT))
    except (signing.BadSignature, TypeError, ValueError):
        return True
    return time.time() - shown < MIN_SECONDS


def honeypot_tripped(request):
    return bool((request.POST.get(HONEYPOT_FIELD) or "").strip()) if request.method == "POST" else False


def _client_ip(request):
    try:
        from analytics import ip as iputil
        return iputil.client_ip(request)[0] or ""
    except Exception:
        return request.META.get("REMOTE_ADDR", "")


def verify_token(token, secret, ip=""):
    """True / False from Cloudflare. Network trouble -> None (the caller decides)."""
    data = {"secret": secret, "response": token}
    if ip:
        data["remoteip"] = ip
    try:
        r = requests.post(VERIFY_URL, data=data, timeout=6)
        payload = r.json()
    except (requests.RequestException, ValueError):
        log.warning("turnstile: verification service unreachable")
        return None
    if not payload.get("success"):
        log.info("turnstile: rejected %s", ",".join(payload.get("error-codes") or []))
    return bool(payload.get("success"))


def check(request, form_key):
    """None = OK to continue; otherwise the message to show the visitor."""
    if honeypot_tripped(request):
        log.info("spam: honeypot filled on %s", form_key)
        return FAILED
    if too_fast(request):
        log.info("spam: form sent too fast on %s", form_key)
        return "That was very quick! Please wait a moment and send it again."
    s = _settings()
    if not s.turnstile_on_for(form_key):
        return None
    token = _token(request)
    if not token:
        return FAILED
    ok = verify_token(token, s.turnstile_secret_key, _client_ip(request))
    if ok is None:
        # Cloudflare unreachable: don't lose real customers' orders/messages because of it.
        return None
    return None if ok else FAILED
