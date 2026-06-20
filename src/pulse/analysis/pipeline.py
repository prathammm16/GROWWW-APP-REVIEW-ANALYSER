"""Phase 2 orchestration: cluster (2a) + summarize (2b)."""

from __future__ import annotations

import json
import logging
import random
from pathlib import Path

from pulse.analysis.clustering import cluster_reviews
from pulse.analysis.embeddings import load_or_compute_embeddings
from pulse.analysis.summarizer import GroqSummarizer, SummarizationError
from pulse.config import PulseConfig, load_config
from pulse.ingestion.google_play import load_reviews
from pulse.iso_week import current_iso_week, parse_iso_week
from pulse.models import AnalysisResult, Review, stored_to_review
from pulse.paths import analysis_path, clusters_path, ensure_data_dirs

logger = logging.getLogger(__name__)


class AnalysisError(Exception):
    """Raised when the analysis pipeline fails."""


def _sample_reviews(reviews: list[Review], max_reviews: int, iso_week: str) -> list[Review]:
    if len(reviews) <= max_reviews:
        return reviews
    year, week = parse_iso_week(iso_week)
    rng = random.Random(year * 100 + week)
    indices = sorted(rng.sample(range(len(reviews)), max_reviews))
    return [reviews[i] for i in indices]


def reviews_from_bundle(config: PulseConfig) -> list[Review]:
    bundle = load_reviews()
    app_id = config.google_play.app_id
    locale = config.ingestion.lang
    return [stored_to_review(s, app_id, locale) for s in bundle.reviews]


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(
            payload.model_dump(mode="json") if hasattr(payload, "model_dump") else payload,
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def cluster_only(
    reviews: list[Review],
    iso_week: str,
    config: PulseConfig | None = None,
    *,
    force_recompute: bool = False,
) -> AnalysisResult:
    """Run Phase 2a only (no LLM)."""
    cfg = config or load_config()
    ensure_data_dirs()

    sampled = _sample_reviews(reviews, cfg.analysis.max_reviews, iso_week)
    embeddings, content_hash = load_or_compute_embeddings(
        sampled,
        iso_week,
        cfg.analysis,
        force_recompute=force_recompute,
    )
    cluster_result = cluster_reviews(
        sampled,
        embeddings,
        iso_week,
        content_hash,
        top_k=cfg.analysis.top_themes,
    )
    _write_json(clusters_path(iso_week), cluster_result)

    return AnalysisResult(
        iso_week=iso_week,
        review_count=len(sampled),
        themes=[],
        clusters=cluster_result,
    )


def analyze(
    iso_week: str | None = None,
    config: PulseConfig | None = None,
    reviews: list[Review] | None = None,
    *,
    force_recompute: bool = False,
    skip_llm: bool = False,
) -> AnalysisResult:
    """Run Phase 2a + 2b on normalized reviews."""
    cfg = config or load_config()
    ensure_data_dirs()
    week = iso_week or current_iso_week()

    review_list = reviews if reviews is not None else reviews_from_bundle(cfg)
    if not review_list:
        raise AnalysisError("No reviews to analyze — run `pulse fetch` first")

    sampled = _sample_reviews(review_list, cfg.analysis.max_reviews, week)
    embeddings, content_hash = load_or_compute_embeddings(
        sampled,
        week,
        cfg.analysis,
        force_recompute=force_recompute,
    )
    cluster_result = cluster_reviews(
        sampled,
        embeddings,
        week,
        content_hash,
        top_k=cfg.analysis.top_themes,
    )
    _write_json(clusters_path(week), cluster_result)

    themes = []
    tokens_used = 0
    groq_requests = 0

    if not skip_llm:
        try:
            summarizer = GroqSummarizer(cfg)
            themes = summarizer.summarize_clusters(cluster_result)
            tokens_used = summarizer.quota.tokens_used
            groq_requests = summarizer.quota.requests_made
        except SummarizationError as exc:
            raise AnalysisError(str(exc)) from exc

    result = AnalysisResult(
        iso_week=week,
        review_count=len(sampled),
        themes=themes,
        clusters=cluster_result,
        tokens_used=tokens_used,
        groq_requests=groq_requests,
    )
    _write_json(analysis_path(week), result)

    if themes:
        from pulse.rendering.pipeline import render_and_save

        render_and_save(result, cfg)

    return result
