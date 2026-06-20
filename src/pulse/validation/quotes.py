"""Verbatim quote must be substring of source review."""

from __future__ import annotations

import re

from pulse.models import Theme, ThemeQuote


def normalize_for_match(text: str) -> str:
    """Collapse whitespace for substring checks."""
    return re.sub(r"\s+", " ", text.strip())


def quote_in_source(quote: str, source_text: str) -> bool:
    """Return True if quote appears verbatim (after whitespace normalize) in source."""
    q = normalize_for_match(quote)
    if not q:
        return False
    return q in normalize_for_match(source_text)


def validate_quote_candidates(
    candidates: list[str],
    source_texts: dict[int, str],
    *,
    min_length: int = 20,
    max_quotes: int = 3,
) -> list[ThemeQuote]:
    """Keep quotes that are substrings of a cluster source review."""
    validated: list[ThemeQuote] = []

    for candidate in candidates:
        if len(candidate.strip()) < min_length:
            continue
        for review_index, source in source_texts.items():
            if quote_in_source(candidate, source):
                validated.append(
                    ThemeQuote(
                        text=candidate.strip(),
                        source_review_index=review_index,
                        validated=True,
                    )
                )
                break
        if len(validated) >= max_quotes:
            break

    return validated


def validate_theme_quotes(
    theme: Theme,
    source_texts: dict[int, str],
    *,
    min_length: int = 20,
    min_valid: int = 1,
) -> Theme:
    """Validate theme quotes; raise if too few remain."""
    quotes = validate_quote_candidates(
        [q.text for q in theme.quotes],
        source_texts,
        min_length=min_length,
        max_quotes=3,
    )
    if len(quotes) < min_valid:
        raise ValueError(
            f"Theme {theme.title!r} has {len(quotes)} valid quotes (need ≥ {min_valid})"
        )
    return theme.model_copy(update={"quotes": quotes})
