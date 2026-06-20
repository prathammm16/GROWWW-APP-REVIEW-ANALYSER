"""Phase 2 tests — clustering, quotes, summarizer mocks."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import numpy as np
import pytest

from pulse.analysis.clustering import (
    cluster_reviews,
    select_representative_reviews,
)
from pulse.analysis.pipeline import cluster_only
from pulse.analysis.summarizer import GroqSummarizer, _parse_llm_json
from pulse.config import load_config
from pulse.models import Cluster, ClusterMember, Review, Theme, ThemeQuote
from pulse.validation.quotes import quote_in_source, validate_quote_candidates


def _make_reviews(n: int) -> list[Review]:
    now = datetime.now(timezone.utc)
    reviews: list[Review] = []
    templates = [
        ("withdrawal takes too long and money stuck in app for days", 1),
        ("great ui very easy to navigate for beginners learning stocks", 5),
        ("app crashes during market hours very frustrating experience", 1),
        ("mtf charges are too high and deducted without clear notice", 1),
        ("customer support never responds to my complaint tickets", 2),
        ("charts show wrong price data compared to other brokers", 1),
        ("mutual fund search does not find funds by partial name", 3),
        ("love the simple interface and fast deposit withdrawal flow", 5),
    ]
    for i in range(n):
        text, rating = templates[i % len(templates)]
        reviews.append(
            Review(
                review_id=f"r-{i}",
                app_id="com.nextbillion.groww",
                rating=rating,
                text=f"{text} review number {i}",
                published_at=now,
                fetched_at=now,
            )
        )
    return reviews


def test_quote_in_source_substring():
    source = "The app freezes when the market opens, very frustrating."
    assert quote_in_source("app freezes when the market opens", source)
    assert not quote_in_source("totally different quote", source)


def test_validate_quote_candidates_min_length():
    sources = {0: "This is a long enough review about withdrawal delays and bank issues."}
    quotes = validate_quote_candidates(
        ["short", "withdrawal delays and bank issues"],
        sources,
        min_length=20,
    )
    assert len(quotes) == 1
    assert quotes[0].validated
    assert quotes[0].source_review_index == 0


def test_cluster_reviews_produces_ranked_clusters():
    reviews = _make_reviews(80)
    rng = np.random.default_rng(42)
    embeddings = rng.standard_normal((len(reviews), 16)).astype(np.float32)

    result = cluster_reviews(reviews, embeddings, "2026-W24", "abc123", top_k=5)

    assert result.review_count == 80
    assert len(result.clusters) >= 3
    assert all(c.size > 0 for c in result.clusters)
    scores = [c.rank_score for c in result.clusters]
    assert scores == sorted(scores, reverse=True)


def test_select_representative_reviews_truncates():
    members = [
        ClusterMember(review_index=i, review_id=f"r-{i}", rating=3, text="x" * 500)
        for i in range(30)
    ]
    cluster = Cluster(
        cluster_id=0,
        label=1,
        members=members,
        size=30,
        avg_rating=3.0,
        low_star_fraction=0.0,
        rank_score=1.0,
    )
    samples = select_representative_reviews(cluster, max_reviews=10, max_chars=100)
    assert len(samples) == 10
    assert all(len(s.text) <= 100 for s in samples)


def test_parse_llm_json_with_fences():
    raw = 'Here is output:\n{"title": "Fees", "summary": "High charges", "quote_candidates": [], "actions": []}'
    parsed = _parse_llm_json(raw)
    assert parsed["title"] == "Fees"


def test_groq_summarizer_mock():
    cfg = load_config()
    reviews = _make_reviews(40)
    rng = np.random.default_rng(1)
    embeddings = rng.standard_normal((len(reviews), 16)).astype(np.float32)
    cluster_result = cluster_reviews(reviews, embeddings, "2026-W24", "hash1", top_k=2)

    sample_quote = cluster_result.clusters[0].members[0].text[:80]
    mock_response = MagicMock()
    mock_response.choices = [
        MagicMock(
            message=MagicMock(
                content=json.dumps(
                    {
                        "title": "Withdrawal Issues",
                        "summary": "Users report slow payouts.",
                        "quote_candidates": [sample_quote],
                        "actions": ["Improve payout SLA visibility"],
                    }
                )
            )
        )
    ]
    mock_response.usage = MagicMock(total_tokens=500)

    with patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}):
        with patch("pulse.analysis.summarizer.Groq") as mock_groq_cls:
            mock_client = MagicMock()
            mock_client.chat.completions.create.return_value = mock_response
            mock_groq_cls.return_value = mock_client

            summarizer = GroqSummarizer(cfg, api_key="test-key")
            theme = summarizer.summarize_cluster(cluster_result.clusters[0], rank=0)

    assert theme.title == "Withdrawal Issues"
    assert len(theme.quotes) >= 1
    assert theme.quotes[0].validated


def test_cluster_only_writes_file(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    cfg = load_config()
    reviews = _make_reviews(60)

    with patch("pulse.analysis.embeddings.embed_texts") as mock_embed:
        rng = np.random.default_rng(7)
        mock_embed.return_value = rng.standard_normal((len(reviews), 16)).astype(np.float32)
        result = cluster_only(reviews, "2026-W24", cfg)

    from pulse.paths import clusters_path

    assert clusters_path("2026-W24").is_file()
    assert len(result.clusters.clusters) >= 3
