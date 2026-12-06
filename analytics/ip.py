"""The visitor's public IP, without trusting spoofable headers.

X-Forwarded-For / X-Real-IP are only used when the request reached Django from a proxy listed
in settings.ANALYTICS_TRUSTED_PROXIES (env TRUSTED_PROXIES, comma separated IPs or CIDR
ranges; default the local machine, where nginx runs). Anyone else can put any address in
those headers, so for other peers REMOTE_ADDR is the answer.
For X-Forwarded-For the right-most address that is not a trusted proxy is the client
(entries further left were written by the client itself).
"""
import ipaddress

from django.conf import settings

DEFAULT_TRUSTED = "127.0.0.1,::1"


def _networks():
    raw = getattr(settings, "ANALYTICS_TRUSTED_PROXIES", DEFAULT_TRUSTED) or ""
    nets = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue
    return nets


def parse(value):
    """'1.2.3.4', '[::1]:80', '1.2.3.4:5678', '::ffff:1.2.3.4' -> ip_address or None."""
    v = (value or "").strip().strip('"')
    if not v:
        return None
    if v.startswith("["):              # [IPv6]:port
        v = v[1:].split("]", 1)[0]
    elif v.count(":") == 1:            # IPv4:port
        v = v.split(":", 1)[0]
    try:
        ip = ipaddress.ip_address(v)
    except ValueError:
        return None
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip


def is_trusted(ip, nets=None):
    nets = _networks() if nets is None else nets
    return ip is not None and any(ip.version == n.version and ip in n for n in nets)


def client_ip(request):
    """(ip string or None, raw forwarded header when it was trusted)."""
    remote = parse(request.META.get("REMOTE_ADDR"))
    nets = _networks()
    if remote is None or not is_trusted(remote, nets):
        return (str(remote) if remote else None), ""
    fwd = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if fwd:
        for part in reversed(fwd.split(",")):
            ip = parse(part)
            if ip is None:
                continue
            if not is_trusted(ip, nets):
                return str(ip), fwd[:300]
    real = parse(request.META.get("HTTP_X_REAL_IP"))
    if real is not None:
        return str(real), fwd[:300]
    return str(remote), fwd[:300]


def is_public(ip_str):
    ip = parse(ip_str)
    return bool(ip and ip.is_global)


def mask(ip_str):
    """IPv4 -> /24 (1.2.3.0), IPv6 -> /48. Keeps rough location, drops the household."""
    ip = parse(ip_str)
    if ip is None:
        return None
    prefix = 24 if ip.version == 4 else 48
    return str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False).network_address)


def display(ip_str, full=False):
    """What the admin sees: full IP only for staff allowed to see IP history."""
    if not ip_str:
        return ""
    if full:
        return ip_str
    ip = parse(ip_str)
    if ip is None:
        return ""
    if ip.version == 4:
        a, b, _, _ = str(ip).split(".")
        return f"{a}.{b}.x.x"
    return ":".join(ip.exploded.split(":")[:3]) + ":…"


def ratelimit_ip(request):
    """settings.RATELIMIT_IP_META_KEY: django-ratelimit keys on the trusted client IP."""
    return client_ip(request)[0] or "0.0.0.0"
