"""Deterministic secret and sensitive-token sanitizer for exported blueprints & handoffs (RF-010A)."""

from __future__ import annotations

import re
from typing import Any

from ragforge.errors import SchemaValidationError

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key_block", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----")),
    ("openai_api_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("google_ai_key", re.compile(r"\b(?:AIza[0-9A-Za-z_-]{20,}|AQ\.[A-Za-z0-9_-]{20,})\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_token", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]{16,}")),
    (
        "db_url_password",
        re.compile(r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^:\s/@]+:[^@\s/]+@"),
    ),
    ("ssn_pattern", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
)

_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def sanitize_text(text: str, *, redact_emails: bool = True) -> tuple[str, list[str]]:
    """Redact known secret/credential/PII patterns from free-form text deterministically."""
    cleaned = text
    findings: list[str] = []
    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(cleaned):
            findings.append(label)
            if label == "db_url_password":
                cleaned = pattern.sub("[REDACTED_DB_CREDENTIAL]@", cleaned)
            elif label == "ssn_pattern":
                cleaned = pattern.sub("[REDACTED_PII]", cleaned)
            else:
                cleaned = pattern.sub("[REDACTED_SECRET]", cleaned)

    if redact_emails and _EMAIL_PATTERN.search(cleaned):
        findings.append("email_address")
        cleaned = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", cleaned)

    return cleaned, findings


def sanitize_value(value: Any, *, redact_emails: bool = True) -> tuple[Any, list[str]]:
    """Recursively sanitize strings inside dicts/lists without mutating input objects."""
    if isinstance(value, str):
        return sanitize_text(value, redact_emails=redact_emails)
    if isinstance(value, list):
        out_list: list[Any] = []
        all_findings: list[str] = []
        for item in value:
            s_item, f_item = sanitize_value(item, redact_emails=redact_emails)
            out_list.append(s_item)
            all_findings.extend(f_item)
        return out_list, all_findings
    if isinstance(value, dict):
        out_dict: dict[str, Any] = {}
        all_findings = []
        for k, v in value.items():
            s_val, f_val = sanitize_value(v, redact_emails=redact_emails)
            out_dict[k] = s_val
            all_findings.extend(f_val)
        return out_dict, all_findings
    return value, []


def assert_no_secrets_present(text: str, *, context: str = "exported artifact") -> None:
    """Fail-closed verification asserting zero secret patterns remain in exported text."""
    for label, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            raise SchemaValidationError(
                f"Export blocked: unredacted sensitive pattern '{label}' detected in {context}.",
                details={"pattern": label, "context": context},
            )
