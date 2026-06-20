"""PII scrubbing before LLM and publish."""

from __future__ import annotations

import re

REDACTED = "[REDACTED]"

# Email addresses
EMAIL_PATTERN = re.compile(
    r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
    re.IGNORECASE,
)

# Indian mobile numbers (+91, leading 0, plain 10-digit)
PHONE_PATTERN = re.compile(
    r"(?:\+91[\s-]?)?(?:0)?[6-9]\d{9}\b"
)

# PAN (Indian tax id): 5 letters, 4 digits, 1 letter
PAN_PATTERN = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b", re.IGNORECASE)

# UPI VPA handles
UPI_PATTERN = re.compile(
    r"\b[\w.\-]{2,}@(ybl|oksbi|okhdfcbank|okicici|paytm|axl|ibl|upi)\b",
    re.IGNORECASE,
)

# Long digit sequences that may be account / card numbers (8+ digits)
ACCOUNT_PATTERN = re.compile(r"\b\d{8,}\b")


def scrub_text(text: str) -> str:
    """Redact common PII patterns in review text."""
    if not text:
        return text

    scrubbed = text
    for pattern in (EMAIL_PATTERN, PHONE_PATTERN, PAN_PATTERN, UPI_PATTERN, ACCOUNT_PATTERN):
        scrubbed = pattern.sub(REDACTED, scrubbed)
    return scrubbed


def scrub_review_fields(title: str, body: str, author: str) -> tuple[str, str, str]:
    """Scrub title, body, and author display name."""
    return scrub_text(title), scrub_text(body), scrub_text(author)
