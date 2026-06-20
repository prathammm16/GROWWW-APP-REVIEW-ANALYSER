"""Shared data models."""

from __future__ import annotations

import hashlib
from datetime import datetime

from pydantic import BaseModel, Field


class Review(BaseModel):
    """In-memory Google Play review (used during ingestion pipeline)."""

    review_id: str = Field(..., min_length=1)
    app_id: str = Field(..., min_length=1)
    rating: int = Field(..., ge=1, le=5)
    text: str
    title: str = ""
    author: str = ""
    published_at: datetime
    fetched_at: datetime
    locale: str = "en"

    def combined_text(self) -> str:
        """Title + body for analysis."""
        title = self.title.strip()
        body = self.text.strip()
        if title and body:
            return f"{title}\n{body}"
        return title or body


class StoredReview(BaseModel):
    """Persisted review — rating and text only."""

    rating: int = Field(..., ge=1, le=5)
    text: str = Field(..., min_length=1)


class ReviewBundle(BaseModel):
    """Persisted review cache (single file for all reviews in the window)."""

    window_weeks: int
    fetched_at: datetime
    window_start: datetime
    window_end: datetime
    review_count: int
    reviews: list[StoredReview]


def to_stored(review: Review) -> StoredReview:
    return StoredReview(rating=review.rating, text=review.text.strip())


def to_stored_many(reviews: list[Review]) -> list[StoredReview]:
    return [to_stored(r) for r in reviews]


def stored_to_review(stored: StoredReview, app_id: str, locale: str = "en") -> Review:
    """Rebuild in-memory Review from persisted slim record (e.g. for analysis)."""
    now = datetime.now().astimezone()
    digest = hashlib.sha256(f"{stored.rating}:{stored.text}".encode()).hexdigest()[:16]
    return Review(
        review_id=f"stored-{digest}",
        app_id=app_id,
        rating=stored.rating,
        text=stored.text,
        published_at=now,
        fetched_at=now,
        locale=locale,
    )


class ClusterMember(BaseModel):
    """One review assigned to a cluster."""

    review_index: int
    review_id: str
    rating: int = Field(..., ge=1, le=5)
    text: str


class Cluster(BaseModel):
    """Ranked theme cluster from Phase 2a."""

    cluster_id: int
    label: int
    members: list[ClusterMember]
    size: int
    avg_rating: float
    low_star_fraction: float
    rank_score: float


class ClusterResult(BaseModel):
    """Output of Phase 2a clustering."""

    iso_week: str
    review_count: int
    clusters: list[Cluster]
    noise_count: int
    used_fallback: bool
    content_hash: str


class ThemeQuote(BaseModel):
    """Validated verbatim quote for a theme."""

    text: str
    source_review_index: int
    validated: bool = False


class Theme(BaseModel):
    """LLM-produced theme from Phase 2b."""

    cluster_id: int
    rank: int
    title: str
    summary: str
    quotes: list[ThemeQuote]
    actions: list[str]


class AnalysisResult(BaseModel):
    """Full Phase 2 output (2a + 2b)."""

    iso_week: str
    review_count: int
    themes: list[Theme]
    clusters: ClusterResult
    tokens_used: int = 0
    groq_requests: int = 0


class ReportEmail(BaseModel):
    subject: str
    html_body: str
    text_body: str
    recipients: list[str] = Field(default_factory=list)


class ReportMetadata(BaseModel):
    review_count: int
    theme_count: int
    window_weeks: int
    generated_at: datetime
    source: str = "Google Play Store"
    product: str = "groww"
    display_name: str = "Groww"
    embedding_model: str = ""
    llm_model: str = ""
    tokens_used: int = 0
    groq_requests: int = 0
    used_cluster_fallback: bool = False


class PulseReport(BaseModel):
    """Rendered weekly pulse — Doc section + email teaser."""

    idempotency_key: str
    iso_week: str
    section_heading: str
    doc_content: str
    markdown: str
    email: ReportEmail
    metadata: ReportMetadata
