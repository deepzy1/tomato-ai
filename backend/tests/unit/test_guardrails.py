"""Unit tests for Indian PII redaction, blocked-topic policy, and JSON schema validation."""

import pytest

from app.core.errors import GatewayError
from app.gateway.guardrails import (
    build_json_repair_messages,
    enforce_blocked_topics,
    find_blocked_topic,
    redact_messages,
    redact_text,
    validate_json_response,
)
from app.gateway.schemas import ChatMessage


def test_pii_redaction_indian_phone_formats_and_spares_order_ids() -> None:
    text = (
        "Call +91 9876543210, or +91-9876543210, or 09876543210, or 9123456789 "
        "for order ORD-1001 and ORD-1002 or ORD-1234567890."
    )
    res = redact_text(text)
    assert res.pii_redacted is True
    assert "PHONE" in res.redacted_types
    assert "9876543210" not in res.text
    assert "9123456789" not in res.text
    assert res.text.count("[PHONE_REDACTED]") == 4
    assert "ORD-1001" in res.text
    assert "ORD-1002" in res.text
    assert "ORD-1234567890" in res.text


def test_pii_redaction_email_aadhaar_and_pan() -> None:
    text = (
        "User rahul.verma@example.co.in. has Aadhaar 2345 6789 0123 "
        "(alt 2345-6789-0123 / 234567890123) and PAN ABCDE1234F for ORD-1003."
    )
    res = redact_text(text)
    assert res.pii_redacted is True
    assert set(res.redacted_types) == {"EMAIL", "AADHAAR", "PAN"}
    assert "rahul.verma@example.co.in" not in res.text
    assert "2345" not in res.text
    assert "ABCDE1234F" not in res.text
    assert "[EMAIL_REDACTED]" in res.text
    assert res.text.count("[AADHAAR_REDACTED]") == 3
    assert "[PAN_REDACTED]" in res.text
    assert "ORD-1003" in res.text


def test_pii_redaction_messages_and_rule_toggles() -> None:
    msgs = [
        ChatMessage(role="system", content="Support agent for ORD-1001"),
        ChatMessage(
            role="user",
            content=[{"type": "text", "text": "Phone 9876543210 email a@b.com PAN ABCDE1234F"}],
        ),
    ]
    redacted, flag, types = redact_messages(msgs, pii_rules={"phone": True, "email": False, "pan": True})
    assert flag is True
    assert set(types) == {"PHONE", "PAN"}
    assert redacted[0].content == "Support agent for ORD-1001"
    user_text = redacted[1].content[0]["text"]  # type: ignore[index]
    assert "[PHONE_REDACTED]" in user_text
    assert "[PAN_REDACTED]" in user_text
    assert "a@b.com" in user_text


def test_blocked_topics_matching_and_400_error() -> None:
    msgs_gambling = [ChatMessage(role="user", content="Let's play online casino poker!")]
    assert find_blocked_topic(msgs_gambling, ["gambling", "violence"]) == "gambling"

    with pytest.raises(GatewayError) as exc_info:
        enforce_blocked_topics(msgs_gambling, ["gambling"])
    assert exc_info.value.status_code == 400
    assert exc_info.value.code == "blocked_topic"

    msgs_custom = [ChatMessage(role="user", content="Tell me about unapproved financial advice.")]
    assert find_blocked_topic(msgs_custom, ["unapproved_financial_advice"]) == "unapproved_financial_advice"

    msgs_clean = [ChatMessage(role="user", content="Check refund status for ORD-1001.")]
    assert find_blocked_topic(msgs_clean, ["gambling", "violence"]) is None
    enforce_blocked_topics(msgs_clean, ["gambling", "violence"])


def test_json_schema_validation_and_repair_prompt() -> None:
    response_format = {
        "type": "json_schema",
        "json_schema": {
            "name": "refund_check",
            "schema": {
                "type": "object",
                "required": ["order_id", "refund_eligible"],
                "properties": {
                    "order_id": {"type": "string"},
                    "refund_eligible": {"type": "boolean"},
                },
            },
        },
    }

    ok_invalid_json, err1 = validate_json_response("{bad json", response_format)
    assert ok_invalid_json is False
    assert err1 and "Invalid JSON" in err1

    ok_missing_field, err2 = validate_json_response('{"order_id": "ORD-1001"}', response_format)
    assert ok_missing_field is False
    assert err2 and "refund_eligible" in err2

    ok_valid, err3 = validate_json_response(
        '{"order_id": "ORD-1001", "refund_eligible": false}', response_format
    )
    assert ok_valid is True
    assert err3 is None

    repair_msgs = build_json_repair_messages(
        [ChatMessage(role="user", content="Check ORD-1001")],
        '{"order_id": "ORD-1001"}',
        err2 or "",
        response_format,
    )
    assert len(repair_msgs) == 3
    assert repair_msgs[1].role == "assistant"
    assert repair_msgs[2].role == "user"
    assert "refund_eligible" in str(repair_msgs[2].content)
