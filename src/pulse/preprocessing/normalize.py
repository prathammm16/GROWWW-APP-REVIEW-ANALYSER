"""Dedup, date filter, text cleanup, and content quality filters."""

from __future__ import annotations

import re
from datetime import datetime

from langdetect import LangDetectException, detect_langs

from pulse.iso_week import ensure_utc, rolling_window_bounds
from pulse.models import Review

# Broad emoji / pictograph coverage (flags, symbols, emoticons, etc.)
EMOJI_PATTERN = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0001F900-\U0001F9FF"
    "\U0001F1E0-\U0001F1FF"
    "\U00002300-\U000023FF"
    "\U0000FE00-\U0000FE0F"
    "\U0000200D"
    "]",
    flags=re.UNICODE,
)

DEFAULT_MIN_WORD_COUNT = 8
DEFAULT_REQUIRED_LANGUAGE = "en"
MIN_LANG_DETECT_LENGTH = 20


def normalize_text(text: str) -> str:
    """Trim and collapse internal whitespace."""
    return " ".join(text.split())


def word_count(text: str) -> int:
    normalized = normalize_text(text)
    if not normalized:
        return 0
    return len(normalized.split())


def contains_emoji(text: str) -> bool:
    return bool(EMOJI_PATTERN.search(text))


def is_required_language(text: str, required_language: str = DEFAULT_REQUIRED_LANGUAGE) -> bool:
    """Keep reviews detected as the configured language (default English)."""
    normalized = normalize_text(text)
    if len(normalized) < MIN_LANG_DETECT_LENGTH:
        # Very short text: require ASCII letters only for English
        if required_language == "en":
            letters = [c for c in normalized if c.isalpha()]
            if not letters:
                return False
            return all(ord(c) < 128 for c in letters)
        return False

    try:
        candidates = detect_langs(normalized)
    except LangDetectException:
        return False

    if not candidates:
        return False

    top = candidates[0]
    return top.lang == required_language and top.prob >= 0.85


def passes_content_filters(
    review: Review,
    *,
    min_word_count: int = DEFAULT_MIN_WORD_COUNT,
    required_language: str = DEFAULT_REQUIRED_LANGUAGE,
) -> bool:
    """Drop short, emoji, or non-target-language reviews."""
    combined = normalize_text(review.combined_text())
    if word_count(combined) < min_word_count:
        return False
    if contains_emoji(combined):
        return False
    if not is_required_language(combined, required_language):
        return False
    return True


def filter_by_window(
    reviews: list[Review],
    iso_week: str,
    window_weeks: int,
) -> list[Review]:
    """Keep reviews whose published_at falls in the rolling window."""
    window_start, window_end = rolling_window_bounds(iso_week, window_weeks)
    kept: list[Review] = []

    for review in reviews:
        published = ensure_utc(review.published_at)
        if window_start <= published <= window_end:
            kept.append(review)

    return kept


def deduplicate_reviews(reviews: list[Review]) -> list[Review]:
    """Deduplicate by review_id; keep the latest published_at."""
    by_id: dict[str, Review] = {}

    for review in reviews:
        existing = by_id.get(review.review_id)
        if existing is None or review.published_at > existing.published_at:
            by_id[review.review_id] = review

    return sorted(by_id.values(), key=lambda r: r.published_at, reverse=True)


def preprocess_reviews(
    reviews: list[Review],
    iso_week: str,
    window_weeks: int,
    *,
    min_word_count: int = DEFAULT_MIN_WORD_COUNT,
    required_language: str = DEFAULT_REQUIRED_LANGUAGE,
) -> list[Review]:
    """Apply window filter, dedup, and content quality filters."""
    windowed = filter_by_window(reviews, iso_week, window_weeks)
    deduped = deduplicate_reviews(windowed)
    return [
        r
        for r in deduped
        if passes_content_filters(
            r,
            min_word_count=min_word_count,
            required_language=required_language,
        )
    ]
