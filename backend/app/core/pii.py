import re
from dataclasses import dataclass

_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "email",
        re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
        "[REDACTED_EMAIL]",
    ),
    (
        "ssn",
        re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
        "[REDACTED_SSN]",
    ),
    (
        "card",
        re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"),
        "[REDACTED_CARD]",
    ),
    (
        "phone",
        re.compile(r"(?<!\w)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\w)"),
        "[REDACTED_PHONE]",
    ),
)


@dataclass(frozen=True)
class RedactionResult:
    """Result of deterministic stakeholder PII scrubbing prior to external cloud LLM calls."""

    redacted_text: str
    redactions_count: int
    categories: list[str]


def redact_pii(text: str) -> RedactionResult:
    """Scrub customer emails, SSNs, payment cards, and phone numbers from outbound text."""
    if not text:
        return RedactionResult(redacted_text=text, redactions_count=0, categories=[])

    scrubbed = text
    total_count = 0
    found_categories: list[str] = []

    for category, pattern, replacement in _PATTERNS:
        scrubbed, count = pattern.subn(replacement, scrubbed)
        if count > 0:
            total_count += count
            found_categories.append(category)

    return RedactionResult(
        redacted_text=scrubbed,
        redactions_count=total_count,
        categories=sorted(found_categories),
    )
