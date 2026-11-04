"""Production settings overlay with strict fail-fast security validation."""

import ipaddress
import os
import re
from urllib.parse import urlsplit

from cryptography.fernet import Fernet

from .base import *  # noqa: F401,F403

if os.getenv("DJANGO_ENV", "").strip().lower() != "production":
    raise RuntimeError("DJANGO_ENV=production is required when loading production settings.")

DEBUG = False


def _required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} must be explicitly configured in production.")
    return value


def _reject_placeholder(name: str, value: str) -> None:
    normalized = value.strip().lower()
    placeholders = {
        "change-me",
        "changeme",
        "password",
        "secret",
        "secret-key",
        "your-secret-key",
        "replace-me",
        "example",
        "mydatabase",
        "myuser",
        "mypassword",
    }
    if (
        normalized in placeholders
        or normalized.startswith("change-me-")
        or normalized.startswith("your-")
        or "example.com" in normalized
    ):
        raise RuntimeError(f"{name} still contains a placeholder value.")


# Deployment profile and database must be explicit. Never silently run
# production against the local SQLite fallback from base.py.
_debug_value = _required_env("DJANGO_DEBUG").lower()
if _debug_value not in {"false", "0", "f", "no", "off", "true", "1", "t", "yes", "on"}:
    raise RuntimeError("DJANGO_DEBUG must be an explicit boolean in production.")
if _debug_value in {"true", "1", "t", "yes", "on"}:
    raise RuntimeError("DJANGO_DEBUG must be false in production.")

_secret_key = _required_env("DJANGO_SECRET_KEY")
_reject_placeholder("DJANGO_SECRET_KEY", _secret_key)
if len(_secret_key) < 50:
    raise RuntimeError("DJANGO_SECRET_KEY must contain at least 50 characters in production.")
if SECRET_KEY != _secret_key:
    raise RuntimeError("The effective SECRET_KEY does not match DJANGO_SECRET_KEY.")

_db_name = _required_env("DB_NAME")
_db_user = _required_env("DB_USER")
_db_password = _required_env("DB_PASSWORD")
_db_host = _required_env("DB_HOST")
_db_port = _required_env("DB_PORT")
_reject_placeholder("DB_PASSWORD", _db_password)
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise RuntimeError("Production must use PostgreSQL; SQLite is not permitted.")
if DATABASES["default"]["NAME"] != _db_name:
    raise RuntimeError("Production database configuration is incomplete or inconsistent.")
if not _db_user or not _db_host or not _db_port.isdigit() or not 1 <= int(_db_port) <= 65535:
    raise RuntimeError("DB_USER, DB_HOST and a valid DB_PORT are required in production.")
_reject_placeholder("DB_NAME", _db_name)
_reject_placeholder("DB_USER", _db_user)

_allowed_hosts = _required_env("ALLOWED_HOSTS")
_reject_placeholder("ALLOWED_HOSTS", _allowed_hosts)
_host_tokens = [host.strip() for host in _allowed_hosts.split(",")]
if not _host_tokens or any(not host for host in _host_tokens):
    raise RuntimeError("ALLOWED_HOSTS must contain a comma-separated list without empty entries.")
if "*" in _host_tokens:
    raise RuntimeError("ALLOWED_HOSTS must not contain '*'.")

_domain_pattern = re.compile(
    r"^\.?[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)
for _host in _host_tokens:
    if any(character.isspace() for character in _host) or any(
        character in _host for character in "/\\?#@"
    ):
        raise RuntimeError(f"ALLOWED_HOSTS contains an invalid host value: {_host!r}.")
    if _host.lower() in {"localhost", "127.0.0.1", "::1"}:
        raise RuntimeError("Production ALLOWED_HOSTS must not use localhost or loopback addresses.")
    try:
        _ip = ipaddress.ip_address(_host.strip("[]"))
    except ValueError:
        _ip = None
    if _ip is not None and _ip.is_loopback:
        raise RuntimeError("Production ALLOWED_HOSTS must not contain loopback addresses.")
    if _ip is None and not _domain_pattern.fullmatch(_host):
        raise RuntimeError(f"ALLOWED_HOSTS contains an invalid hostname: {_host!r}.")
ALLOWED_HOSTS = _host_tokens

if CORS_ALLOW_ALL_ORIGINS:
    raise RuntimeError("CORS_ALLOW_ALL_ORIGINS must be false in production.")


def _validate_https_origin(name: str, origin: str) -> None:
    parsed = urlsplit(origin)
    try:
        port = parsed.port
    except ValueError as exc:
        raise RuntimeError(f"{name} contains an invalid port.") from exc
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or (port is not None and not 1 <= port <= 65535)
    ):
        raise RuntimeError(f"Every {name} entry must be a valid HTTPS origin in production.")
    if parsed.query or parsed.fragment:
        raise RuntimeError(f"{name} entries must not contain a query or fragment.")
    if name != "AUTH_PUBLIC_BASE_URL" and parsed.path not in {"", "/"}:
        raise RuntimeError(f"{name} entries must not include a path.")


for origin in CORS_ALLOWED_ORIGINS:
    _validate_https_origin("CORS_ALLOWED_ORIGINS", origin)
for origin in CSRF_TRUSTED_ORIGINS:
    _validate_https_origin("CSRF_TRUSTED_ORIGINS", origin)
if CORS_ALLOW_CREDENTIALS and not CORS_ALLOWED_ORIGINS:
    raise RuntimeError("CORS credentials require an explicit HTTPS origin allowlist.")

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = int(os.getenv("SECURE_HSTS_SECONDS", "31536000"))
if SECURE_HSTS_SECONDS < 31536000:
    raise RuntimeError("SECURE_HSTS_SECONDS must be at least one year in production.")
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

JWT_SIGNING_KEY = _required_env("JWT_SIGNING_KEY")
_reject_placeholder("JWT_SIGNING_KEY", JWT_SIGNING_KEY)
if len(JWT_SIGNING_KEY) < 64:
    raise RuntimeError("JWT_SIGNING_KEY must contain at least 64 characters in production.")
if JWT_SIGNING_KEY == SECRET_KEY:
    raise RuntimeError("JWT_SIGNING_KEY must be different from DJANGO_SECRET_KEY.")
JWT_AUDIENCE = _required_env("JWT_AUDIENCE")
JWT_ISSUER = _required_env("JWT_ISSUER")
_reject_placeholder("JWT_AUDIENCE", JWT_AUDIENCE)
_reject_placeholder("JWT_ISSUER", JWT_ISSUER)

SIMPLE_JWT = {
    **SIMPLE_JWT,
    "SIGNING_KEY": JWT_SIGNING_KEY,
    "AUDIENCE": JWT_AUDIENCE,
    "ISSUER": JWT_ISSUER,
}

_trust_proxy_ssl = os.getenv("TRUST_PROXY_SSL", "false").strip().lower()
if _trust_proxy_ssl not in {"false", "0", "f", "no", "off", "true", "1", "t", "yes", "on"}:
    raise RuntimeError("TRUST_PROXY_SSL must be an explicit boolean when provided.")
if _trust_proxy_ssl in {"true", "1", "t", "yes", "on"}:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
else:
    SECURE_PROXY_SSL_HEADER = None

TOTP_ENCRYPTION_KEY = _required_env("TOTP_ENCRYPTION_KEY")
try:
    Fernet(TOTP_ENCRYPTION_KEY.encode("utf-8"))
except (TypeError, ValueError) as exc:
    raise RuntimeError("TOTP_ENCRYPTION_KEY must be a valid Fernet key in production.") from exc

AUTH_PUBLIC_BASE_URL = _required_env("AUTH_PUBLIC_BASE_URL").rstrip("/")
_validate_https_origin("AUTH_PUBLIC_BASE_URL", AUTH_PUBLIC_BASE_URL)

# Defense in depth: these are security invariants, not deployment toggles.
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
