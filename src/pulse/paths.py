"""Filesystem paths and runtime data directory setup."""

from __future__ import annotations

import os
from pathlib import Path

from pulse.config import project_root

ACTUAL_REVIEWS_FILE = "actual_reviews.json"
NORMALIZED_REVIEWS_FILE = "normalized_reviews.json"

DATA_SUBDIRS = ("raw", "embeddings", "clusters", "analysis", "reports", "ledger", "delivery")


def data_root() -> Path:
    env_dir = os.environ.get("PULSE_DATA_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return project_root() / "data"


def raw_dir() -> Path:
    return data_root() / "raw"


def actual_reviews_path() -> Path:
    return raw_dir() / ACTUAL_REVIEWS_FILE


def normalized_reviews_path() -> Path:
    return raw_dir() / NORMALIZED_REVIEWS_FILE


def embeddings_dir(iso_week: str) -> Path:
    return data_root() / "embeddings" / iso_week


def embeddings_path(iso_week: str) -> Path:
    return embeddings_dir(iso_week) / "embeddings.npy"


def embeddings_meta_path(iso_week: str) -> Path:
    return embeddings_dir(iso_week) / "embeddings.meta.json"


def clusters_dir(iso_week: str) -> Path:
    return data_root() / "clusters" / iso_week


def clusters_path(iso_week: str) -> Path:
    return clusters_dir(iso_week) / "clusters.json"


def analysis_dir(iso_week: str) -> Path:
    return data_root() / "analysis" / iso_week


def analysis_path(iso_week: str) -> Path:
    return analysis_dir(iso_week) / "analysis.json"


def reports_dir() -> Path:
    return data_root() / "reports"


def week_reports_dir(iso_week: str) -> Path:
    return reports_dir() / iso_week


def report_path(iso_week: str) -> Path:
    return week_reports_dir(iso_week) / "report.json"


def report_markdown_path(iso_week: str) -> Path:
    return week_reports_dir(iso_week) / "report.md"


def ledger_dir() -> Path:
    return data_root() / "ledger"


def ledger_path(iso_week: str) -> Path:
    return ledger_dir() / f"{iso_week}.json"


def delivery_dir() -> Path:
    return data_root() / "delivery"


def docs_idempotency_path() -> Path:
    return delivery_dir() / "docs_idempotency.json"


def mail_idempotency_path() -> Path:
    return delivery_dir() / "mail_idempotency.json"


def ensure_data_dirs() -> Path:
    """Create all top-level data directories."""
    root = data_root()
    for sub in DATA_SUBDIRS:
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root
