"""Local sentence-transformer embeddings with per-week cache.

Default model: ``BAAI/bge-small-en-v1.5`` (BGE-small). All review texts are encoded
as same-type passages for clustering — no query/passage prefix needed.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import numpy as np

from pulse.config import AnalysisConfig
from pulse.models import Review
from pulse.paths import embeddings_dir, embeddings_meta_path, embeddings_path

logger = logging.getLogger(__name__)

_model_cache: dict[str, object] = {}


def reviews_content_hash(reviews: list[Review]) -> str:
    """Stable hash of review corpus for cache invalidation."""
    parts = sorted(f"{r.rating}:{r.text.strip()}" for r in reviews)
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def _get_model(model_name: str):
    if model_name not in _model_cache:
        from sentence_transformers import SentenceTransformer

        logger.info("Loading embedding model %s", model_name)
        _model_cache[model_name] = SentenceTransformer(model_name)
    return _model_cache[model_name]


def embed_texts(texts: list[str], model_name: str) -> np.ndarray:
    """Embed review texts; returns float32 matrix (n, dim)."""
    if not texts:
        return np.empty((0, 0), dtype=np.float32)

    model = _get_model(model_name)
    vectors = model.encode(
        texts,
        batch_size=64,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    return np.asarray(vectors, dtype=np.float32)


def _load_cached(iso_week: str, content_hash: str, model_name: str) -> np.ndarray | None:
    meta_path = embeddings_meta_path(iso_week)
    vec_path = embeddings_path(iso_week)
    if not meta_path.is_file() or not vec_path.is_file():
        return None

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("content_hash") != content_hash or meta.get("model_name") != model_name:
        return None

    return np.load(vec_path)


def _save_cache(iso_week: str, vectors: np.ndarray, content_hash: str, model_name: str) -> None:
    out_dir = embeddings_dir(iso_week)
    out_dir.mkdir(parents=True, exist_ok=True)
    np.save(embeddings_path(iso_week), vectors)
    embeddings_meta_path(iso_week).write_text(
        json.dumps(
            {
                "content_hash": content_hash,
                "model_name": model_name,
                "count": int(vectors.shape[0]),
                "dim": int(vectors.shape[1]) if vectors.ndim == 2 else 0,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def load_or_compute_embeddings(
    reviews: list[Review],
    iso_week: str,
    analysis: AnalysisConfig,
    *,
    force_recompute: bool = False,
) -> tuple[np.ndarray, str]:
    """Return (vectors, content_hash); use disk cache when valid."""
    content_hash = reviews_content_hash(reviews)
    if not force_recompute:
        cached = _load_cached(iso_week, content_hash, analysis.embedding_model)
        if cached is not None:
            logger.info("Using cached embeddings for %s (%s reviews)", iso_week, cached.shape[0])
            return cached, content_hash

    texts = [r.text.strip() for r in reviews]
    vectors = embed_texts(texts, analysis.embedding_model)
    _save_cache(iso_week, vectors, content_hash, analysis.embedding_model)
    logger.info("Computed embeddings for %s (%s reviews)", iso_week, len(reviews))
    return vectors, content_hash
