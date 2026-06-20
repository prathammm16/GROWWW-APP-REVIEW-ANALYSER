"""Idempotency checks and audit records per ISO week."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field

from pulse.paths import ensure_data_dirs, ledger_path


class RunStatus(str, Enum):
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


class DocDeliveryRecord(BaseModel):
    document_id: str = ""
    section_heading: str = ""
    section_link: str = ""


class EmailDeliveryRecord(BaseModel):
    mode: str = ""
    message_id: str = ""
    draft_id: str = ""
    recipients: list[str] = Field(default_factory=list)


class RunLedgerEntry(BaseModel):
    idempotency_key: str
    product: str
    iso_week: str
    mode: str
    status: RunStatus
    started_at: datetime
    completed_at: datetime | None = None
    review_count: int | None = None
    theme_count: int | None = None
    doc: DocDeliveryRecord | None = None
    email: EmailDeliveryRecord | None = None
    error: str | None = None


def make_idempotency_key(product: str, iso_week: str) -> str:
    """Stable key for a product + ISO week run."""
    return f"{product}:{iso_week}"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def load_entry(iso_week: str) -> RunLedgerEntry | None:
    """Load ledger entry for an ISO week, or ``None`` if not found."""
    path = ledger_path(iso_week)
    if not path.is_file():
        return None
    return RunLedgerEntry.model_validate_json(path.read_text(encoding="utf-8"))


def save_entry(entry: RunLedgerEntry) -> None:
    """Atomically persist a ledger entry."""
    ensure_data_dirs()
    path = ledger_path(entry.iso_week)
    tmp = path.with_suffix(".json.tmp")
    payload = entry.model_dump(mode="json")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def should_short_circuit(
    entry: RunLedgerEntry | None,
    *,
    mode: str,
    force: bool,
) -> bool:
    """
    Return True when a run should exit early with the existing ledger entry.

  Dry-run never short-circuits (no delivery side effects). Live modes short-circuit
    when a prior run completed successfully unless ``force`` is set.
    """
    if force or mode == "dry-run":
        return False
    if entry is None:
        return False
    return entry.status in (RunStatus.COMPLETED, RunStatus.PARTIAL)


def start_run(
    product: str,
    iso_week: str,
    *,
    mode: str,
) -> RunLedgerEntry:
    """Create or reset a ledger entry to ``pending``."""
    entry = RunLedgerEntry(
        idempotency_key=make_idempotency_key(product, iso_week),
        product=product,
        iso_week=iso_week,
        mode=mode,
        status=RunStatus.PENDING,
        started_at=utc_now(),
    )
    save_entry(entry)
    return entry


def complete_run(
    entry: RunLedgerEntry,
    *,
    review_count: int,
    theme_count: int,
    doc: DocDeliveryRecord | None = None,
    email: EmailDeliveryRecord | None = None,
    status: RunStatus = RunStatus.COMPLETED,
) -> RunLedgerEntry:
    """Mark a run as completed (or partial) with Layer 2 / delivery metadata."""
    updated = entry.model_copy(
        update={
            "status": status,
            "completed_at": utc_now(),
            "review_count": review_count,
            "theme_count": theme_count,
            "doc": doc,
            "email": email,
            "error": None,
        }
    )
    save_entry(updated)
    return updated


def fail_run(entry: RunLedgerEntry, error: str) -> RunLedgerEntry:
    """Mark a run as failed with an error message."""
    updated = entry.model_copy(
        update={
            "status": RunStatus.FAILED,
            "completed_at": utc_now(),
            "error": error,
        }
    )
    save_entry(updated)
    return updated


def format_status(entry: RunLedgerEntry | None, iso_week: str) -> str:
    """Human-readable status line for CLI output."""
    if entry is None:
        return f"{iso_week}: not found"

    parts = [
        f"{iso_week}: {entry.status.value}",
        f"mode={entry.mode}",
        f"started={entry.started_at.isoformat()}",
    ]
    if entry.completed_at:
        parts.append(f"completed={entry.completed_at.isoformat()}")
    if entry.review_count is not None:
        parts.append(f"reviews={entry.review_count}")
    if entry.theme_count is not None:
        parts.append(f"themes={entry.theme_count}")
    if entry.doc and entry.doc.section_link:
        parts.append(f"doc={entry.doc.section_link}")
    if entry.email and entry.email.message_id:
        parts.append(f"message_id={entry.email.message_id}")
    if entry.error:
        parts.append(f"error={entry.error}")
    return " | ".join(parts)
