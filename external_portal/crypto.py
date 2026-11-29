"""AES-256-GCM encryption and wrapping; no plaintext key in the database."""
import base64
import binascii
import hashlib
import hmac
import json
import os


class CredentialUnavailable(Exception):
    pass


def parse_key(value):
    """Standard or URL-safe base64, exactly 32 bytes, including padding."""
    try:
        key = base64.b64decode(value.strip(), altchars=b'-_', validate=True)
        if len(key) != 32:
            raise ValueError
        return key
    except (ValueError, TypeError, AttributeError, binascii.Error, UnicodeError):
        raise CredentialUnavailable('Enter a Base64 key representing exactly 32 random bytes.') from None


def _wrap_key(secret):
    # Dedicated domain-separated key derived from the existing server secret.
    if not secret:
        raise CredentialUnavailable('Server encryption is unavailable.')
    return hmac.new(secret.encode('utf-8'), b'clasvanta.external-portal.key-wrap.v2', hashlib.sha256).digest()


def _encrypt(key, raw, aad):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        nonce = os.urandom(12)
        return base64.urlsafe_b64encode(nonce + AESGCM(key).encrypt(nonce, raw, aad)).decode('ascii')
    except (ImportError, ValueError, TypeError):
        raise CredentialUnavailable('Credential encryption is unavailable.') from None


def _decrypt(key, ciphertext, aad):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.exceptions import InvalidTag
    except ImportError:
        raise CredentialUnavailable('Credential encryption is unavailable.') from None
    try:
        raw = base64.b64decode(ciphertext, altchars=b'-_', validate=True)
        if len(raw) < 28:
            raise ValueError
        return AESGCM(key).decrypt(raw[:12], raw[12:], aad)
    except (InvalidTag, ValueError, TypeError, binascii.Error, UnicodeError):
        raise CredentialUnavailable('Credentials are unavailable. Contact the super administrator.') from None


def wrap_key(key, secret):
    if len(key) != 32:
        raise CredentialUnavailable('Invalid encryption key.')
    return _encrypt(_wrap_key(secret), key, b'clasvanta.external-portal.wrapped-key.v2')


def unwrap_key(value, secret):
    key = _decrypt(_wrap_key(secret), value, b'clasvanta.external-portal.wrapped-key.v2')
    if len(key) != 32:
        raise CredentialUnavailable('Credential encryption is unavailable.')
    return key


def _aad(user_id, role, url):
    return json.dumps(['clasvanta.external-portal.credentials.v2', user_id, role, url],
                      ensure_ascii=True, separators=(',', ':')).encode('ascii')


def seal(key, user_id, role, url, username, password):
    raw = json.dumps([username, password], ensure_ascii=False).encode('utf-8')
    return _encrypt(key, raw, _aad(user_id, role, url))


def unseal(key, user_id, role, url, ciphertext):
    try:
        pair = json.loads(_decrypt(key, ciphertext, _aad(user_id, role, url)).decode('utf-8'))
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(x, str) and x for x in pair):
            raise ValueError
        return tuple(pair)
    except (ValueError, UnicodeError):
        raise CredentialUnavailable('Credentials are unavailable. Contact the super administrator.') from None
