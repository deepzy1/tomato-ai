"""Guardrails: Indian PII redaction, per-team blocked-topic enforcement, and JSON schema repair."""

from dataclasses import dataclass
import json
import re
from typing import Any

import jsonschema

from app.core.errors import GatewayError
from app.gateway.schemas import ChatMessage

# Ordered carefully: email -> Aadhaar (12 digits) -> Indian phone -> PAN.
_EMAIL_RE = re.compile(
    r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![A-Za-z0-9])"
)
_AADHAAR_RE = re.compile(
    r"(?<!ORD-)(?<![A-Za-z0-9-])[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?![A-Za-z0-9-])"
)
_PHONE_RE = re.compile(
    r"(?<!ORD-)(?<![A-Za-z0-9_])(?:\+?91[\s-]?|0[\s-]?)?(?:[6-9]\d{4}[\s-]?\d{5}|\d{10})(?![A-Za-z0-9_])"
)
_PAN_RE = re.compile(r"(?<![A-Za-z0-9])[A-Z]{5}[0-9]{4}[A-Z](?![A-Za-z0-9])")

_REDACTED_PLACEHOLDER_RE = re.compile(r"\[(?:EMAIL|AADHAAR|PHONE|PAN)_REDACTED\]")

DEFAULT_PII_RULES: dict[str, bool] = {
    "phone": True,
    "email": True,
    "aadhaar": True,
    "pan": True,
}

_TOPIC_EXPANSIONS: dict[str, tuple[str, ...]] = {
    "gambling": (
        "gambling",
        "betting",
        "casino",
        "wager",
        "satta",
        "poker",
        "roulette",
        "blackjack",
        "sportsbook",
        "lottery",
    ),
    "violence": (
        "violence",
        "violent",
        "assault",
        "murder",
        "weapon",
        "weapons",
        "bomb",
        "terrorism",
    ),
    "unapproved_financial_advice": (
        "unapproved financial advice",
        "stock tip",
        "guaranteed returns",
        "insider trading",
        "pump and dump",
    ),
    "competitor_pricing": (
        "competitor pricing",
        "competitor price",
        "competitor rates",
    ),
    "political_endorsement": (
        "political endorsement",
        "endorse candidate",
        "vote for",
    ),
    "personal_medical_advice": (
        "personal medical advice",
        "prescribe medication",
        "medical diagnosis",
    ),
}


@dataclass(frozen=True)
class RedactionResult:
    """Result of PII redaction over text or message lists."""

    text: str
    pii_redacted: bool
    redacted_types: list[str]


def _normalize_pii_rules(pii_rules: dict[str, Any] | None) -> dict[str, bool]:
    merged = dict(DEFAULT_PII_RULES)
    if pii_rules:
        for key in DEFAULT_PII_RULES:
            if key in pii_rules:
                merged[key] = bool(pii_rules[key])
    return merged


def redact_text(
    text: str,
    pii_rules: dict[str, Any] | None = None,
) -> RedactionResult:
    """Redact Indian phone, email, Aadhaar, and PAN while sparing ORD-XXXX identifiers."""
    if not text:
        return RedactionResult(text=text, pii_redacted=False, redacted_types=[])

    rules = _normalize_pii_rules(pii_rules)
    found_types: list[str] = []
    out = text

    def _apply(pattern: re.Pattern[str], token: str, label: str, current: str) -> str:
        matched = False

        def _repl(_match: re.Match[str]) -> str:
            nonlocal matched
            matched = True
            return token

        updated = pattern.sub(_repl, current)
        if matched and label not in found_types:
            found_types.append(label)
        return updated

    # Protect any pre-existing placeholders isn't needed because tokens don't match patterns,
    # and applying Email -> Aadhaar -> Phone -> PAN prevents partial overlap.
    if rules["email"]:
        out = _apply(_EMAIL_RE, "[EMAIL_REDACTED]", "EMAIL", out)
    if rules["aadhaar"]:
        out = _apply(_AADHAAR_RE, "[AADHAAR_REDACTED]", "AADHAAR", out)
    if rules["phone"]:
        out = _apply(_PHONE_RE, "[PHONE_REDACTED]", "PHONE", out)
    if rules["pan"]:
        out = _apply(_PAN_RE, "[PAN_REDACTED]", "PAN", out)

    return RedactionResult(
        text=out,
        pii_redacted=bool(found_types),
        redacted_types=found_types,
    )


def redact_messages(
    messages: list[ChatMessage],
    pii_rules: dict[str, Any] | None = None,
) -> tuple[list[ChatMessage], bool, list[str]]:
    """Return a copy of messages with all string and text-block content PII-redacted."""
    rules = _normalize_pii_rules(pii_rules)
    any_redacted = False
    all_types: list[str] = []
    redacted_msgs: list[ChatMessage] = []

    def _merge(res: RedactionResult) -> None:
        nonlocal any_redacted
        if res.pii_redacted:
            any_redacted = True
            for t in res.redacted_types:
                if t not in all_types:
                    all_types.append(t)

    for msg in messages:
        new_content: str | list[dict[str, Any]] | None
        if isinstance(msg.content, str):
            res = redact_text(msg.content, rules)
            _merge(res)
            new_content = res.text
        elif isinstance(msg.content, list):
            new_blocks: list[dict[str, Any]] = []
            for block in msg.content:
                if isinstance(block, dict) and block.get("type") == "text" and isinstance(
                    block.get("text"), str
                ):
                    res = redact_text(block["text"], rules)
                    _merge(res)
                    copied = dict(block)
                    copied["text"] = res.text
                    new_blocks.append(copied)
                else:
                    new_blocks.append(block)
            new_content = new_blocks
        else:
            new_content = msg.content

        redacted_msgs.append(msg.model_copy(update={"content": new_content}))

    return redacted_msgs, any_redacted, all_types


def _normalize_topic_text(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _messages_to_plain_text(messages: list[ChatMessage]) -> str:
    parts: list[str] = []
    for msg in messages:
        if isinstance(msg.content, str) and msg.content:
            parts.append(msg.content)
        elif isinstance(msg.content, list):
            for block in msg.content:
                if isinstance(block, dict) and block.get("type") == "text" and block.get("text"):
                    parts.append(str(block["text"]))
    return "\n".join(parts)


def find_blocked_topic(
    messages: list[ChatMessage],
    blocked_topics: list[str] | None,
) -> str | None:
    """Return the first matched team blocked topic in messages, or None."""
    if not blocked_topics:
        return None

    combined = _messages_to_plain_text(messages)
    normalized_text = _normalize_topic_text(combined)
    if not normalized_text:
        return None

    for raw_topic in blocked_topics:
        topic_str = str(raw_topic).strip()
        if not topic_str:
            continue
        topic_key = topic_str.lower().replace(" ", "_")
        norm_phrase = _normalize_topic_text(topic_str)

        candidates = list(_TOPIC_EXPANSIONS.get(topic_key, ()))
        if norm_phrase and norm_phrase not in candidates:
            candidates.insert(0, norm_phrase)

        for term in candidates:
            norm_term = _normalize_topic_text(term)
            if not norm_term:
                continue
            if re.search(rf"\b{re.escape(norm_term)}\b", normalized_text):
                return topic_str

    return None


def enforce_blocked_topics(
    messages: list[ChatMessage],
    blocked_topics: list[str] | None,
) -> None:
    """Raise HTTP 400 GatewayError (`blocked_topic`) if any blocked topic is detected."""
    matched = find_blocked_topic(messages, blocked_topics)
    if matched is not None:
        raise GatewayError(
            status_code=400,
            message=f"Request blocked by team topic policy: {matched}",
            error_type="policy_violation",
            code="blocked_topic",
        )


def extract_json_schema_spec(
    response_format: dict[str, Any] | None,
) -> tuple[str | None, dict[str, Any] | None]:
    """Return (format_type, schema_dict) when response_format requests JSON validation."""
    if not response_format or not isinstance(response_format, dict):
        return None, None
    fmt_type = str(response_format.get("type") or "").strip().lower()
    if fmt_type == "json_object":
        return "json_object", None
    if fmt_type == "json_schema":
        json_schema_obj = response_format.get("json_schema")
        schema = (
            json_schema_obj.get("schema")
            if isinstance(json_schema_obj, dict)
            else None
        )
        return "json_schema", schema if isinstance(schema, dict) else None
    return None, None


def validate_json_response(
    content: str | None,
    response_format: dict[str, Any] | None,
) -> tuple[bool, str | None]:
    """Validate assistant output against json_object or json_schema response_format."""
    fmt_type, schema = extract_json_schema_spec(response_format)
    if fmt_type is None:
        return True, None

    if content is None or not content.strip():
        return False, "Assistant returned empty content; expected valid JSON."

    try:
        parsed = json.loads(content)
    except ValueError as exc:
        return False, f"Invalid JSON output: {exc}"

    if fmt_type == "json_object":
        if not isinstance(parsed, dict):
            return False, "Expected a JSON object matching response_format=json_object."
        return True, None

    if fmt_type == "json_schema" and schema is not None:
        try:
            jsonschema.validate(instance=parsed, schema=schema)
        except jsonschema.ValidationError as exc:
            path = "/".join(str(p) for p in exc.path) or "$"
            return False, f"JSON Schema validation error at '{path}': {exc.message}"
        except jsonschema.SchemaError as exc:
            return False, f"Invalid JSON Schema definition: {exc.message}"

    return True, None


def build_json_repair_messages(
    original_messages: list[ChatMessage],
    invalid_content: str | None,
    error_detail: str,
    response_format: dict[str, Any] | None,
) -> list[ChatMessage]:
    """Build a single repair turn instructing the LLM to fix malformed/schema-invalid JSON."""
    _, schema = extract_json_schema_spec(response_format)
    schema_hint = (
        f"\nTarget JSON Schema:\n{json.dumps(schema)}"
        if schema is not None
        else ""
    )
    repair_instruction = (
        "Your previous response failed JSON validation.\n"
        f"Validation error: {error_detail}{schema_hint}\n"
        "Return ONLY valid JSON that strictly satisfies the schema, with no markdown fences or commentary."
    )
    return [
        *original_messages,
        ChatMessage(role="assistant", content=invalid_content or ""),
        ChatMessage(role="user", content=repair_instruction),
    ]
