"""Phase 4 tests — ledger and idempotency."""

from __future__ import annotations

import json

import pytest

from pulse.iso_week import iter_iso_weeks
from pulse.ledger.runs import (
    RunStatus,
    complete_run,
    fail_run,
    format_status,
    load_entry,
    make_idempotency_key,
    save_entry,
    should_short_circuit,
    start_run,
)
from pulse.paths import ledger_path


def test_make_idempotency_key():
    assert make_idempotency_key("groww", "2026-W24") == "groww:2026-W24"


def test_ledger_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))

    entry = start_run("groww", "2026-W24", mode="dry-run")
    assert entry.status == RunStatus.PENDING
    assert entry.idempotency_key == "groww:2026-W24"

    path = ledger_path("2026-W24")
    assert path.is_file()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["iso_week"] == "2026-W24"
    assert payload["status"] == "pending"

    loaded = load_entry("2026-W24")
    assert loaded is not None
    assert loaded.idempotency_key == entry.idempotency_key

    completed = complete_run(loaded, review_count=100, theme_count=5)
    assert completed.status == RunStatus.COMPLETED
    assert completed.review_count == 100
    assert completed.theme_count == 5
    assert completed.completed_at is not None

    reloaded = load_entry("2026-W24")
    assert reloaded is not None
    assert reloaded.status == RunStatus.COMPLETED


def test_fail_run_updates_status(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    entry = start_run("groww", "2026-W25", mode="live")
    failed = fail_run(entry, "network error")
    assert failed.status == RunStatus.FAILED
    assert failed.error == "network error"
    assert load_entry("2026-W25").status == RunStatus.FAILED


def test_should_short_circuit_completed_live():
    from datetime import datetime, timezone

    from pulse.ledger.runs import RunLedgerEntry

    completed = RunLedgerEntry(
        idempotency_key="groww:2026-W24",
        product="groww",
        iso_week="2026-W24",
        mode="live",
        status=RunStatus.COMPLETED,
        started_at=datetime.now(timezone.utc),
    )
    assert should_short_circuit(completed, mode="live", force=False) is True
    assert should_short_circuit(completed, mode="live", force=True) is False
    assert should_short_circuit(completed, mode="dry-run", force=False) is False
    assert should_short_circuit(None, mode="live", force=False) is False


def test_should_short_circuit_partial():
    from datetime import datetime, timezone

    from pulse.ledger.runs import RunLedgerEntry

    partial = RunLedgerEntry(
        idempotency_key="groww:2026-W24",
        product="groww",
        iso_week="2026-W24",
        mode="live",
        status=RunStatus.PARTIAL,
        started_at=datetime.now(timezone.utc),
    )
    assert should_short_circuit(partial, mode="live", force=False) is True
    assert should_short_circuit(partial, mode="draft-email-only", force=False) is True


def test_format_status_not_found():
    assert format_status(None, "2026-W99") == "2026-W99: not found"


def test_iter_iso_weeks_range():
    weeks = iter_iso_weeks("2026-W20", "2026-W24")
    assert weeks == [
        "2026-W20",
        "2026-W21",
        "2026-W22",
        "2026-W23",
        "2026-W24",
    ]


def test_iter_iso_weeks_invalid_range():
    with pytest.raises(ValueError, match="after"):
        iter_iso_weeks("2026-W24", "2026-W20")


def test_load_entry_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    assert load_entry("2026-W01") is None


def test_save_entry_overwrites(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    entry = start_run("groww", "2026-W24", mode="dry-run")
    entry = complete_run(entry, review_count=1, theme_count=1)
    entry = entry.model_copy(update={"review_count": 999})
    save_entry(entry)
    loaded = load_entry("2026-W24")
    assert loaded.review_count == 999
