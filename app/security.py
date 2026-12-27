"""Passwords (salted PBKDF2), session tokens and role permissions."""
import hashlib
import hmac
import secrets

from app import config


def hash_password(password, salt=None):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, config.PASSWORD_ITERATIONS)
    return f"pbkdf2_sha256${config.PASSWORD_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored_hash):
    try:
        scheme, iterations, salt_hex, hash_hex = stored_hash.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(digest.hex(), hash_hex)
    except (ValueError, AttributeError):
        return False


def new_token():
    return secrets.token_urlsafe(32)


def has_permission(role, permission):
    return permission in config.ROLE_PERMISSIONS.get(role, set())
