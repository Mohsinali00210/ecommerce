"""Server-side checks shared by every public form (contact, review, question, checkout address, signup).

Each function returns the cleaned value or raises django.core.exceptions.ValidationError with a message
a customer understands. DRF serializers accept these errors in validate_<field>() as they are.
"""
import re

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

PHONE_HINT = "Enter a Pakistani mobile number, e.g. 0300-1234567."
_URL = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(?:com|net|org|xyz|top|ru|cn|info|io|link|click)\b)", re.I)
_NAME = re.compile(r"^[^\W\d_]+(?:[ .'\-]{1,2}[^\W\d_]+)*\.?$", re.U)      # letters (any script) + space . ' -
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def squash(value):
    """Trim, drop control characters, collapse runs of spaces (keeps line breaks)."""
    value = _CONTROL.sub("", str(value or ""))
    lines = [" ".join(line.split()) for line in value.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip()


def pk_mobile(value, required=True):
    """'0300-1234567', '0300 1234567', '+92 300 1234567', '923001234567', '3001234567' -> '03001234567'."""
    raw = str(value or "").strip()
    if not raw:
        if required:
            raise ValidationError("Mobile number is required.")
        return ""
    if re.search(r"[^\d\s\-+()]", raw):
        raise ValidationError(PHONE_HINT)
    digits = re.sub(r"\D", "", raw)
    if digits.startswith("0092"):
        digits = digits[4:]
    elif digits.startswith("92") and len(digits) == 12:
        digits = digits[2:]
    if len(digits) == 10 and digits.startswith("3"):
        digits = "0" + digits
    if not re.fullmatch(r"03\d{9}", digits):
        raise ValidationError(PHONE_HINT)
    return digits


def person_name(value, label="Name", min_len=2, max_len=100):
    value = squash(value).replace("\n", " ")
    if not value:
        raise ValidationError(f"{label} is required.")
    if len(value) < min_len:
        raise ValidationError(f"{label} must be at least {min_len} characters.")
    if len(value) > max_len:
        raise ValidationError(f"{label} must be at most {max_len} characters.")
    if _URL.search(value) or not _NAME.match(value):
        raise ValidationError(f"{label} can only contain letters, spaces, dots, apostrophes and hyphens.")
    return value


def email(value, required=True):
    value = squash(value).lower()
    if not value:
        if required:
            raise ValidationError("Email is required.")
        return ""
    if len(value) > 254:
        raise ValidationError("Email address is too long.")
    try:
        validate_email(value)
    except ValidationError:
        raise ValidationError("Enter a valid email address, e.g. name@example.com.")
    return value


def text(value, label, min_len=0, max_len=1000, max_links=2, required=True, single_line=False):
    """Free text (message, review, question, street address). Too many links = spam."""
    value = squash(value)
    if single_line:
        value = value.replace("\n", " ")
    if not value:
        if required:
            raise ValidationError(f"{label} is required.")
        return ""
    if len(value) < min_len:
        raise ValidationError(f"{label} must be at least {min_len} characters.")
    if len(value) > max_len:
        raise ValidationError(f"{label} must be at most {max_len} characters (now {len(value)}).")
    if max_links is not None and len(_URL.findall(value)) > max_links:
        raise ValidationError(f"{label} has too many links.")
    return value


def city(value):
    value = squash(value).replace("\n", " ")
    if not value:
        raise ValidationError("City is required.")
    if len(value) > 100 or not re.fullmatch(r"[^\W\d_][^\W_]*(?:[ .'\-][^\W_]+)*\.?", value, re.U):
        raise ValidationError("Enter a valid city name.")
    return value


def postal_code(value, required=False):
    value = re.sub(r"\s", "", str(value or ""))
    if not value:
        if required:
            raise ValidationError("Postal code is required.")
        return ""
    if not re.fullmatch(r"\d{5}", value):
        raise ValidationError("Postal codes in Pakistan have 5 digits, e.g. 54000.")
    return value


def collect(checks):
    """Run {field: callable} and return (values, errors) - for views that show errors under each field."""
    values, errors = {}, {}
    for field, fn in checks.items():
        try:
            values[field] = fn()
        except ValidationError as e:
            errors[field] = e.messages[0]
    return values, errors
