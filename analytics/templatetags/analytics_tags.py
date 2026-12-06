from django import template

from analytics import ip as iputil

register = template.Library()


@register.filter
def ipshow(value, full=False):
    """Full IP for staff allowed to see IP history, masked (1.2.x.x) for everyone else."""
    return iputil.display(value, bool(full))


@register.filter
def hms(secs):
    secs = int(secs or 0)
    if secs >= 3600:
        return f"{secs // 3600}h {secs % 3600 // 60:02d}m"
    return f"{secs // 60}m {secs % 60:02d}s" if secs >= 60 else f"{secs}s"
