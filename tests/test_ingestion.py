"""Tests for ingestion pipeline with mocked Play fetch."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from pulse.config import IngestionConfig, PulseConfig, load_config
from pulse.ingestion.google_play import fetch_reviews, load_reviews
from pulse.paths import actual_reviews_path, normalized_reviews_path
from pulse.preprocessing.pii import REDACTED

LONG_ENGLISH = (
    "The application works well for daily investing and portfolio tracking needs"
)
LONG_ENGLISH_WITH_EMAIL = (
    "Bad support experience overall please email me at leak@example.com for help now"
)


def _play_item(
    review_id: str,
    content: str,
    at: datetime,
    score: int = 4,
    user: str = "Test User",
) -> dict:
    return {
        "reviewId": review_id,
        "userName": user,
        "userImage": "",
        "content": content,
        "score": score,
        "thumbsUpCount": 0,
        "reviewCreatedVersion": None,
        "at": at,
        "replyContent": None,
        "repliedAt": None,
        "appVersion": None,
    }


class _FakePages:
    def __init__(self, pages: list[list[dict]]):
        self.pages = pages
        self.calls = 0

    def __call__(self, app_id, ingestion, continuation_token):
        if continuation_token is not None and self.calls >= len(self.pages):
            return [], None
        batch = self.pages[self.calls] if self.calls < len(self.pages) else []
        self.calls += 1
        token = f"token-{self.calls}" if self.calls < len(self.pages) else None
        return batch, token


@pytest.fixture
def sample_config(tmp_path) -> PulseConfig:
    cfg = load_config()
    return cfg.model_copy(
        update={
            "ingestion": IngestionConfig(
                page_size=200,
                max_pages=5,
                request_delay_seconds=0,
                max_retries=1,
            )
        }
    )


def test_fetch_writes_single_cache_files(tmp_path, monkeypatch, sample_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))

    in_window = datetime(2026, 6, 10, 10, 0, tzinfo=timezone.utc)
    pages = [
        [
            _play_item("r1", LONG_ENGLISH, in_window),
            _play_item("r2", LONG_ENGLISH_WITH_EMAIL, in_window),
            _play_item("r3", "too short", in_window),
        ]
    ]
    fetcher = _FakePages(pages)

    reviews = fetch_reviews(sample_config, reference_iso_week="2026-W24", page_fetcher=fetcher)

    assert len(reviews) == 2
    assert REDACTED in reviews[1].text

    actual_path = actual_reviews_path()
    normalized_path = normalized_reviews_path()
    assert actual_path.is_file()
    assert normalized_path.is_file()

    actual = json.loads(actual_path.read_text(encoding="utf-8"))
    normalized = json.loads(normalized_path.read_text(encoding="utf-8"))

    assert actual["review_count"] == 3
    assert normalized["review_count"] == 2
    assert actual["window_weeks"] == sample_config.review_window_weeks
    assert set(actual["reviews"][0].keys()) == {"rating", "text"}

    fetcher.calls = 0
    fetch_reviews(sample_config, reference_iso_week="2026-W24", page_fetcher=fetcher)
    bundle = load_reviews()
    assert bundle.review_count == 2
    assert bundle.reviews[0].rating in range(1, 6)


def test_fetch_reviews_deduplicates_across_pages(tmp_path, monkeypatch, sample_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    at = datetime(2026, 6, 11, tzinfo=timezone.utc)

    pages = [
        [_play_item("dup", "version one of the application is really quite bad overall", at)],
        [
            _play_item(
                "dup",
                "version two updated with better features and improved stability now",
                at.replace(day=12),
            )
        ],
    ]
    reviews = fetch_reviews(
        sample_config,
        reference_iso_week="2026-W24",
        page_fetcher=_FakePages(pages),
    )
    assert len(reviews) == 1
    assert "version two" in reviews[0].text

    actual = json.loads(actual_reviews_path().read_text(encoding="utf-8"))
    assert actual["review_count"] == 1
