"""Unit tests for configuration, API key security, and error formatting."""

import hashlib
import json

from app.core.config import Settings
from app.core.errors import GatewayError, openai_error_payload, openai_error_response
from app.core.security import API_KEY_PREFIX, generate_api_key, hash_api_key, mask_api_key


def test_generate_api_key_format_and_uniqueness() -> None:
    key1 = generate_api_key()
    key2 = generate_api_key()

    assert key1.startswith(API_KEY_PREFIX)
    assert key2.startswith(API_KEY_PREFIX)
    assert key1 != key2
    assert len(key1) == len(API_KEY_PREFIX) + 24


def test_mask_api_key_preserves_prefix_and_last4() -> None:
    raw = "tomato_live_AbCdEfGhIjKlMnOpQrSt1234"
    masked = mask_api_key(raw)

    assert masked.startswith(API_KEY_PREFIX)
    assert masked.endswith("1234")
    assert "AbCdEf" not in masked
    assert mask_api_key("") == ""
    assert mask_api_key("custom_secret_9876") == "••••••••••9876"


def test_hash_api_key_is_deterministic_sha256() -> None:
    raw = generate_api_key()
    expected = hashlib.sha256(raw.encode("utf-8")).hexdigest()

    assert hash_api_key(raw) == expected
    assert hash_api_key(raw) == hash_api_key(raw)
    assert len(hash_api_key(raw)) == 64


def test_settings_defaults_without_provider_keys(monkeypatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("ENABLE_EVAL_TEST_HOOKS", raising=False)
    monkeypatch.delenv("USD_TO_INR_RATE", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)

    cfg = Settings(_env_file=None)

    assert cfg.APP_ENV == "development"
    assert cfg.APP_VERSION == "0.1.0"
    assert cfg.USD_TO_INR_RATE == 85.0
    assert cfg.ENABLE_EVAL_TEST_HOOKS is False
    assert cfg.OPENAI_API_KEY is None
    assert cfg.GEMINI_API_KEY is None
    assert cfg.OPENROUTER_API_KEY is None


def test_openai_error_formatting() -> None:
    payload = openai_error_payload(
        message="Invalid API key",
        error_type="authentication_error",
        code="invalid_api_key",
        param="authorization",
    )
    assert payload == {
        "error": {
            "message": "Invalid API key",
            "type": "authentication_error",
            "param": "authorization",
            "code": "invalid_api_key",
        }
    }

    resp = openai_error_response(
        status_code=429,
        message="Rate limit exceeded",
        error_type="rate_limit_error",
        code="rate_limit_exceeded",
        headers={"Retry-After": "12"},
    )
    assert resp.status_code == 429
    assert resp.headers["Retry-After"] == "12"
    assert json.loads(resp.body)["error"]["code"] == "rate_limit_exceeded"

    err = GatewayError(
        message="Blocked",
        status_code=400,
        error_type="policy_violation",
        code="blocked_topic",
    )
    assert err.status_code == 400
    assert err.code == "blocked_topic"
