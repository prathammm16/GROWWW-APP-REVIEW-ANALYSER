"""Unit tests for preprocessing — dedup, window filter, and content filters."""

from datetime import datetime, timezone

from pulse.models import Review
from pulse.preprocessing.normalize import (
    contains_emoji,
    deduplicate_reviews,
    filter_by_window,
    is_required_language,
    passes_content_filters,
    preprocess_reviews,
    word_count,
)

LONG_ENGLISH = (
    "The application works well for daily investing and portfolio tracking needs"
)
HINDI_TEXT = "यह ऐप बहुत अच्छा है और मुझे हमेशा पसंद आता है हर दिन"
EMOJI_TEXT = "This application is really great and I enjoy using it every single day 😊"


def _review(
    review_id: str,
    published_at: datetime,
    text: str = LONG_ENGLISH,
    rating: int = 3,
) -> Review:
    now = datetime.now(timezone.utc)
    return Review(
        review_id=review_id,
        app_id="com.nextbillion.groww",
        rating=rating,
        text=text,
        published_at=published_at,
        fetched_at=now,
    )


def test_word_count_requires_eight_words():
    assert word_count("one two three four five six seven") == 7
    assert word_count(LONG_ENGLISH) >= 8


def test_contains_emoji():
    assert contains_emoji(EMOJI_TEXT)
    assert not contains_emoji(LONG_ENGLISH)


def test_is_required_language_english_only():
    assert is_required_language(LONG_ENGLISH, "en")
    assert not is_required_language(HINDI_TEXT, "en")


def test_deduplicate_keeps_latest_published_at():
    older = _review("a", datetime(2026, 6, 1, tzinfo=timezone.utc), text="older " + LONG_ENGLISH)
    newer = _review("a", datetime(2026, 6, 10, tzinfo=timezone.utc), text="newer " + LONG_ENGLISH)
    result = deduplicate_reviews([older, newer])
    assert len(result) == 1
    assert result[0].text.startswith("newer")


def test_filter_by_window_keeps_in_range_only():
    inside = _review("in", datetime(2026, 6, 10, 12, 0, tzinfo=timezone.utc))
    outside = _review("out", datetime(2025, 1, 1, tzinfo=timezone.utc))
    result = filter_by_window([inside, outside], "2026-W24", window_weeks=10)
    assert [r.review_id for r in result] == ["in"]


def test_drop_short_reviews():
    short = _review("short", datetime(2026, 6, 10, tzinfo=timezone.utc), text="only five words here")
    assert not passes_content_filters(short)
    assert passes_content_filters(_review("ok", datetime(2026, 6, 10, tzinfo=timezone.utc)))


def test_drop_emoji_reviews():
    emoji_review = _review("emo", datetime(2026, 6, 10, tzinfo=timezone.utc), text=EMOJI_TEXT)
    assert not passes_content_filters(emoji_review)


def test_drop_non_english_reviews():
    hindi_review = _review("hi", datetime(2026, 6, 10, tzinfo=timezone.utc), text=HINDI_TEXT)
    assert not passes_content_filters(hindi_review)


def test_preprocess_applies_all_filters():
    at = datetime(2026, 6, 10, tzinfo=timezone.utc)
    good = _review("good", at)
    short = _review("short", at, text="too few words only")
    emoji = _review("emoji", at, text=EMOJI_TEXT)
    hindi = _review("hindi", at, text=HINDI_TEXT)

    processed = preprocess_reviews([good, short, emoji, hindi], "2026-W24", window_weeks=10)
    assert len(processed) == 1
    assert processed[0].review_id == "good"


def test_preprocess_no_duplicate_ids():
    r1 = _review("x", datetime(2026, 6, 9, tzinfo=timezone.utc))
    r2 = _review("x", datetime(2026, 6, 11, tzinfo=timezone.utc))
    processed = preprocess_reviews([r1, r2], "2026-W24", window_weeks=10)
    assert len(processed) == 1
    assert len({r.review_id for r in processed}) == 1
