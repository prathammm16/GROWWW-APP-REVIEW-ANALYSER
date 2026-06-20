"""UMAP + HDBSCAN clustering and cluster ranking (Phase 2a)."""

from __future__ import annotations

import logging
import re
from collections import defaultdict

import hdbscan
import numpy as np
import umap

from pulse.config import AnalysisConfig
from pulse.models import Cluster, ClusterMember, ClusterResult, Review

logger = logging.getLogger(__name__)

MIN_USABLE_CLUSTERS = 3
UMAP_NEIGHBORS = 15
UMAP_COMPONENTS = 8
HDBSCAN_MIN_CLUSTER_SIZE = 20
HDBSCAN_MIN_SAMPLES = 5

FALLBACK_BUCKETS: list[tuple[str, list[str]]] = [
    ("charges_and_fees", ["charge", "fee", "brokerage", "mtf", "interest", "deduct"]),
    ("withdrawal_and_payments", ["withdraw", "payout", "money", "balance", "bank", "refund", "deposit"]),
    ("app_performance", ["bug", "glitch", "crash", "hang", "lag", "loading", "slow", "freeze"]),
    ("trading_and_orders", ["order", "stop loss", "stop-loss", "target", "intraday", "delivery", "lot size"]),
    ("customer_support", ["support", "customer", "complaint", "response", "help", "service"]),
    ("ui_and_usability", ["ui", "ux", "easy", "simple", "interface", "navigate", "beginner"]),
    ("charts_and_data", ["chart", "data", "wrong", "incorrect", "price", "update", "live"]),
    ("mutual_funds_search", ["mutual fund", " mf", "search", " nav"]),
]


class ClusteringError(Exception):
    """Raised when clustering cannot produce usable themes."""


def _cluster_stats(indices: list[int], reviews: list[Review]) -> tuple[float, float]:
    ratings = [reviews[i].rating for i in indices]
    avg = sum(ratings) / len(ratings)
    low_star = sum(1 for r in ratings if r <= 2) / len(ratings)
    return avg, low_star


def _rank_score(size: int, max_size: int, avg_rating: float, low_star_fraction: float) -> float:
    size_norm = size / max_size if max_size else 0.0
    pain = (6.0 - avg_rating) / 5.0
    return 0.4 * size_norm + 0.35 * pain + 0.25 * low_star_fraction


def _build_cluster(
    cluster_id: int,
    label: int,
    indices: list[int],
    reviews: list[Review],
    max_size: int,
) -> Cluster:
    avg_rating, low_star_fraction = _cluster_stats(indices, reviews)
    members = [
        ClusterMember(
            review_index=i,
            review_id=reviews[i].review_id,
            rating=reviews[i].rating,
            text=reviews[i].text,
        )
        for i in indices
    ]
    return Cluster(
        cluster_id=cluster_id,
        label=label,
        members=members,
        size=len(indices),
        avg_rating=round(avg_rating, 3),
        low_star_fraction=round(low_star_fraction, 3),
        rank_score=round(_rank_score(len(indices), max_size, avg_rating, low_star_fraction), 4),
    )


def _run_hdbscan(reduced: np.ndarray) -> np.ndarray:
    clusterer = hdbscan.HDBSCAN(
        min_cluster_size=HDBSCAN_MIN_CLUSTER_SIZE,
        min_samples=HDBSCAN_MIN_SAMPLES,
        metric="euclidean",
        cluster_selection_method="eom",
    )
    return clusterer.fit_predict(reduced)


def _group_by_labels(labels: np.ndarray, reviews: list[Review]) -> list[Cluster]:
    groups: dict[int, list[int]] = defaultdict(list)
    noise_count = 0
    for idx, label in enumerate(labels):
        if label == -1:
            noise_count += 1
            continue
        groups[int(label)].append(idx)

    if not groups:
        return []

    max_size = max(len(v) for v in groups.values())
    clusters: list[Cluster] = []
    for cid, (label, indices) in enumerate(sorted(groups.items(), key=lambda x: -len(x[1]))):
        clusters.append(_build_cluster(cid, label, indices, reviews, max_size))

    clusters.sort(key=lambda c: c.rank_score, reverse=True)
    for rank, cluster in enumerate(clusters):
        cluster.cluster_id = rank

    return clusters


def _fallback_keyword_clusters(reviews: list[Review]) -> list[Cluster]:
    """Rating-sorted keyword buckets when HDBSCAN yields too few clusters."""
    assigned: set[int] = set()
    bucket_members: dict[str, list[int]] = {name: [] for name, _ in FALLBACK_BUCKETS}

    for idx, review in enumerate(reviews):
        text = review.text.lower()
        best_name: str | None = None
        best_hits = 0
        for name, keywords in FALLBACK_BUCKETS:
            hits = sum(1 for kw in keywords if kw in text)
            if hits > best_hits:
                best_hits = hits
                best_name = name
        if best_name and best_hits > 0:
            bucket_members[best_name].append(idx)
            assigned.add(idx)

    # Unassigned → generic low-rating vs high-rating buckets
    for idx, review in enumerate(reviews):
        if idx in assigned:
            continue
        bucket = "general_complaints" if review.rating <= 2 else "general_praise"
        bucket_members.setdefault(bucket, []).append(idx)

    clusters: list[Cluster] = []
    max_size = max((len(v) for v in bucket_members.values() if v), default=1)
    for cid, (name, indices) in enumerate(
        sorted(
            ((n, i) for n, i in bucket_members.items() if i),
            key=lambda x: -len(x[1]),
        )
    ):
        label = -(cid + 1)
        clusters.append(_build_cluster(cid, label, indices, reviews, max_size))

    clusters.sort(key=lambda c: c.rank_score, reverse=True)
    for rank, cluster in enumerate(clusters):
        cluster.cluster_id = rank
    return clusters


def cluster_reviews(
    reviews: list[Review],
    embeddings: np.ndarray,
    iso_week: str,
    content_hash: str,
    *,
    top_k: int | None = None,
) -> ClusterResult:
    """Run UMAP + HDBSCAN; fall back to keyword buckets if needed."""
    if len(reviews) < 10:
        raise ClusteringError(f"Too few reviews to cluster: {len(reviews)}")

    n_neighbors = min(UMAP_NEIGHBORS, len(reviews) - 1)
    n_components = min(UMAP_COMPONENTS, len(reviews) - 2)

    reducer = umap.UMAP(
        n_neighbors=n_neighbors,
        n_components=n_components,
        metric="cosine",
        random_state=42,
    )
    reduced = reducer.fit_transform(embeddings)
    labels = _run_hdbscan(reduced)

    noise_count = int(np.sum(labels == -1))
    clusters = _group_by_labels(labels, reviews)
    used_fallback = False

    if len(clusters) < MIN_USABLE_CLUSTERS:
        logger.warning(
            "HDBSCAN produced %s clusters; using keyword fallback",
            len(clusters),
        )
        clusters = _fallback_keyword_clusters(reviews)
        used_fallback = True
        noise_count = 0

    if top_k is not None:
        clusters = clusters[:top_k]

    return ClusterResult(
        iso_week=iso_week,
        review_count=len(reviews),
        clusters=clusters,
        noise_count=noise_count,
        used_fallback=used_fallback,
        content_hash=content_hash,
    )


def select_representative_reviews(
    cluster: Cluster,
    *,
    max_reviews: int = 20,
    max_chars: int = 300,
) -> list[ClusterMember]:
    """Pick diverse samples for LLM prompt — stratified by rating, truncate text."""
    members = list(cluster.members)
    if len(members) <= max_reviews:
        selected = members
    else:
        by_rating: dict[int, list[ClusterMember]] = defaultdict(list)
        for m in members:
            by_rating[m.rating].append(m)

        selected = []
        ratings = sorted(by_rating.keys())
        while len(selected) < max_reviews:
            added = False
            for rating in ratings:
                bucket = by_rating[rating]
                if bucket:
                    selected.append(bucket.pop(0))
                    added = True
                    if len(selected) >= max_reviews:
                        break
            if not added:
                break

    truncated: list[ClusterMember] = []
    for m in selected:
        text = m.text.strip()
        if len(text) > max_chars:
            text = text[: max_chars - 3].rstrip() + "..."
        truncated.append(m.model_copy(update={"text": text}))
    return truncated


def truncate_for_prompt(text: str, max_chars: int) -> str:
    text = re.sub(r"\s+", " ", text.strip())
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."
