"""Scraper-based Google Play review fetch for Groww."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from google_play_scraper import Sort
from google_play_scraper import reviews as play_reviews

from pulse.config import IngestionConfig, PulseConfig, load_config
from pulse.iso_week import current_iso_week, rolling_window_bounds
from pulse.models import Review, ReviewBundle, to_stored_many
from pulse.paths import actual_reviews_path, ensure_data_dirs, normalized_reviews_path
from pulse.preprocessing.normalize import deduplicate_reviews, preprocess_reviews
from pulse.preprocessing.pipeline import scrub_reviews

logger = logging.getLogger(__name__)


class IngestionError(Exception):
    """Raised when review fetch fails after retries."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _map_play_review(raw: dict[str, Any], app_id: str, locale: str, fetched_at: datetime) -> Review:
    published = raw.get("at")
    if not isinstance(published, datetime):
        raise ValueError(f"Review {raw.get('reviewId')} missing published_at")

    content = (raw.get("content") or "").strip()
    return Review(
        review_id=str(raw["reviewId"]),
        app_id=app_id,
        rating=int(raw["score"]),
        text=content,
        title="",
        author=str(raw.get("userName") or ""),
        published_at=published if published.tzinfo else published.replace(tzinfo=timezone.utc),
        fetched_at=fetched_at,
        locale=locale,
    )


def _fetch_page(
    app_id: str,
    ingestion: IngestionConfig,
    continuation_token: str | None,
) -> tuple[list[dict[str, Any]], str | None]:
    last_error: Exception | None = None

    for attempt in range(1, ingestion.max_retries + 1):
        try:
            batch, token = play_reviews(
                app_id,
                lang=ingestion.lang,
                country=ingestion.country,
                sort=Sort.NEWEST,
                count=ingestion.page_size,
                continuation_token=continuation_token,
            )
            return list(batch), token
        except Exception as exc:
            last_error = exc
            wait = ingestion.retry_backoff_seconds * attempt
            logger.warning(
                "Play fetch attempt %s/%s failed: %s; retrying in %.1fs",
                attempt,
                ingestion.max_retries,
                exc,
                wait,
            )
            time.sleep(wait)

    raise IngestionError(
        f"Failed to fetch Play reviews after {ingestion.max_retries} attempts"
    ) from last_error


def scrape_all_reviews(
    app_id: str,
    ingestion: IngestionConfig,
    *,
    page_fetcher: Callable[
        [str, IngestionConfig, str | None], tuple[list[dict[str, Any]], str | None]
    ] = _fetch_page,
) -> list[dict[str, Any]]:
    """Paginate public Play reviews until token exhausted or page cap hit."""
    all_raw: list[dict[str, Any]] = []
    token: str | None = None

    for page in range(ingestion.max_pages):
        batch, token = page_fetcher(app_id, ingestion, token)
        if not batch:
            break

        all_raw.extend(batch)
        logger.info("Fetched page %s (%s reviews, total %s)", page + 1, len(batch), len(all_raw))

        if not token:
            break

        time.sleep(ingestion.request_delay_seconds)

    return all_raw


def fetch_reviews_from_play(
    config: PulseConfig,
    *,
    page_fetcher: Callable[
        [str, IngestionConfig, str | None], tuple[list[dict[str, Any]], str | None]
    ] = _fetch_page,
) -> list[Review]:
    """Scrape Groww Play reviews and map to Review records (pre-window filter)."""
    fetched_at = _utc_now()
    app_id = config.google_play.app_id
    locale = config.ingestion.lang

    raw_items = scrape_all_reviews(app_id, config.ingestion, page_fetcher=page_fetcher)
    if not raw_items:
        raise IngestionError(f"No reviews returned for app {app_id}")

    reviews: list[Review] = []
    for item in raw_items:
        try:
            reviews.append(_map_play_review(item, app_id, locale, fetched_at))
        except (KeyError, TypeError, ValueError) as exc:
            logger.debug("Skipping malformed review: %s", exc)

    return reviews


def fetch_reviews(
    config: PulseConfig | None = None,
    *,
    reference_iso_week: str | None = None,
    page_fetcher: Callable[
        [str, IngestionConfig, str | None], tuple[list[dict[str, Any]], str | None]
    ] = _fetch_page,
) -> list[Review]:
    """
    Fetch, preprocess, scrub, and persist reviews for the configured window.

    Writes a single cache under ``data/raw/``:
    - ``actual_reviews.json`` — all fetched reviews (deduped, rating + text)
    - ``normalized_reviews.json`` — window + quality filters + PII scrub

    Window length comes from ``review_window_weeks`` in config (default 10).
    """
    cfg = config or load_config()
    ensure_data_dirs()

    window_weeks = cfg.review_window_weeks
    ref_week = reference_iso_week or current_iso_week()
    window_start, window_end = rolling_window_bounds(ref_week, window_weeks)
    fetched_at = _utc_now()

    raw_fetched = fetch_reviews_from_play(cfg, page_fetcher=page_fetcher)
    actual_deduped = deduplicate_reviews(raw_fetched)

    normalized = preprocess_reviews(
        raw_fetched,
        ref_week,
        window_weeks,
        min_word_count=cfg.ingestion.min_word_count,
        required_language=cfg.ingestion.required_language,
    )

    if cfg.safety.pii_scrub:
        processed = scrub_reviews(normalized)
    else:
        processed = normalized

    actual_stored = to_stored_many(actual_deduped)
    normalized_stored = to_stored_many(processed)

    bundle_meta = {
        "window_weeks": window_weeks,
        "fetched_at": fetched_at,
        "window_start": window_start,
        "window_end": window_end,
    }

    _write_bundle(
        actual_reviews_path(),
        ReviewBundle(review_count=len(actual_stored), reviews=actual_stored, **bundle_meta),
    )
    _write_bundle(
        normalized_reviews_path(),
        ReviewBundle(review_count=len(normalized_stored), reviews=normalized_stored, **bundle_meta),
    )

    logger.info(
        "Saved %s normalized / %s actual reviews (%s-week window ending %s)",
        len(processed),
        len(actual_deduped),
        window_weeks,
        ref_week,
    )
    return processed


def load_reviews() -> ReviewBundle:
    """Load persisted normalized review cache."""
    path = normalized_reviews_path()
    if not path.is_file():
        raise FileNotFoundError(f"No saved reviews at {path}")

    with path.open(encoding="utf-8") as f:
        data = json.load(f)

    return ReviewBundle.model_validate(data)


def load_actual_reviews() -> ReviewBundle:
    """Load persisted actual (pre-filter) review cache."""
    path = actual_reviews_path()
    if not path.is_file():
        raise FileNotFoundError(f"No saved reviews at {path}")

    with path.open(encoding="utf-8") as f:
        data = json.load(f)

    return ReviewBundle.model_validate(data)


def _write_bundle(path: Path, bundle: ReviewBundle) -> None:
    """Atomic JSON write for idempotent persistence."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    payload = bundle.model_dump(mode="json")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp_path.replace(path)
