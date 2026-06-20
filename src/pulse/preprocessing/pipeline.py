"""Apply PII scrubbing to review records."""

from __future__ import annotations

from pulse.models import Review
from pulse.preprocessing.pii import scrub_review_fields


def scrub_reviews(reviews: list[Review]) -> list[Review]:
    """Return copies with PII-redacted text fields."""
    scrubbed: list[Review] = []
    for review in reviews:
        title, text, author = scrub_review_fields(review.title, review.text, review.author)
        scrubbed.append(
            review.model_copy(update={"title": title, "text": text, "author": author})
        )
    return scrubbed
