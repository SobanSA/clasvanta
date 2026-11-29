"""Validate an administrator-configured HTTPS link; no remote requests."""
import re
from urllib.parse import urlsplit

_DOMAIN = re.compile(r'(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?\Z')


def approved_url(value):
    if not value or len(value) > 500 or not value.isascii():
        return False
    if any(ord(c) <= 32 or ord(c) == 127 for c in value) or '\\' in value:
        return False
    try:
        parts = urlsplit(value)
        host = parts.hostname
        return bool(parts.scheme == 'https' and host and _DOMAIN.fullmatch(host)
                    and parts.username is None and parts.password is None
                    and parts.port in (None, 443) and not parts.fragment
                    and parts.netloc.lower() in (host, host + ':443'))
    except ValueError:
        return False


def valid_credentials(username, password):
    return (bool(username and username.strip() and password and password.strip())
            and len(username) <= 256 and len(password) <= 512
            and not any(ord(c) < 32 or ord(c) == 127 for v in (username, password) for c in v))
