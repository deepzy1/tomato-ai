"""API key generation, masking, and SHA-256 hashing utilities."""

import hashlib
import secrets

API_KEY_PREFIX = "tomato_live_"


def generate_api_key() -> str:
    """Generate a new API key with the `tomato_live_` prefix and 24 URL-safe chars."""
    return f"{API_KEY_PREFIX}{secrets.token_urlsafe(18)}"


def hash_api_key(raw_key: str) -> str:
    """Return the lowercase SHA-256 hex digest of a raw API key."""
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def mask_api_key(raw_key: str) -> str:
    """Return a non-sensitive masked preview preserving prefix and last 4 characters."""
    if not raw_key:
        return ""
    suffix = raw_key[-4:] if len(raw_key) >= 4 else raw_key
    if raw_key.startswith(API_KEY_PREFIX):
        return f"{API_KEY_PREFIX}••••••••••{suffix}"
    return f"••••••••••{suffix}"
