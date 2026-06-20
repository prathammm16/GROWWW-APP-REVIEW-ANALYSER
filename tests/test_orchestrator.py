"""Phase 4 tests — orchestrator (unit-level, no network/LLM)."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from pulse.ledger.runs import RunStatus, load_entry, start_run
from pulse.models import (
    AnalysisResult,
    ClusterResult,
    PulseReport,
    ReportEmail,
    ReportMetadata,
    Theme,
    ThemeQuote,
)
from pulse.orchestrator import OrchestrationError, RunMode, run_pulse


def _minimal_report(iso_week: str) -> PulseReport:
    return PulseReport(
        idempotency_key=f"groww:{iso_week}",
        iso_week=iso_week,
        section_heading=f"{iso_week} — heading",
        doc_content="# test\n",
        markdown="# test",
        email=ReportEmail(subject="s", html_body="h", text_body="t"),
        metadata=ReportMetadata(
            review_count=10,
            theme_count=1,
            window_weeks=10,
            generated_at=datetime.now(timezone.utc),
        ),
    )


def _minimal_analysis(iso_week: str) -> AnalysisResult:
    theme = Theme(
        cluster_id=0,
        rank=1,
        title="T",
        summary="S",
        quotes=[ThemeQuote(text="quote text here", source_review_index=0, validated=True)],
        actions=["A"],
    )
    return AnalysisResult(
        iso_week=iso_week,
        review_count=10,
        themes=[theme],
        clusters=ClusterResult(
            iso_week=iso_week,
            review_count=10,
            clusters=[],
            noise_count=0,
            used_fallback=False,
            content_hash="x",
        ),
    )


@pytest.fixture
def mock_layer2():
    with patch("pulse.orchestrator._run_layer2") as mock:
        mock.return_value = (_minimal_report("2026-W24"), 10, 1)
        yield mock


def test_run_pulse_dry_run_completes(tmp_path, monkeypatch, mock_layer2):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))

    result = run_pulse("2026-W24", mode=RunMode.DRY_RUN, skip_fetch=True)
    assert result.short_circuited is False
    assert result.report is not None
    assert result.ledger is not None
    assert result.ledger.status == RunStatus.COMPLETED
    mock_layer2.assert_called_once()


def test_run_pulse_short_circuits_completed(tmp_path, monkeypatch, mock_layer2):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    entry = start_run("groww", "2026-W24", mode="live")
    from pulse.ledger.runs import complete_run

    complete_run(entry, review_count=10, theme_count=1)

    result = run_pulse("2026-W24", mode=RunMode.LIVE, skip_fetch=True)
    assert result.short_circuited is True
    mock_layer2.assert_not_called()


def test_run_pulse_force_bypasses_short_circuit(tmp_path, monkeypatch, mock_layer2):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    entry = start_run("groww", "2026-W24", mode="live")
    from pulse.ledger.runs import complete_run

    complete_run(entry, review_count=10, theme_count=1)

    with pytest.raises(OrchestrationError, match="Phase 7"):
        run_pulse("2026-W24", mode=RunMode.LIVE, force=True, skip_fetch=True)

    mock_layer2.assert_called_once()


def test_run_pulse_live_raises_on_delivery_stub(tmp_path, monkeypatch, mock_layer2):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))

    with pytest.raises(OrchestrationError, match="Phase 7"):
        run_pulse("2026-W24", mode=RunMode.LIVE, skip_fetch=True)

    entry = load_entry("2026-W24")
    assert entry is not None
    assert entry.status == RunStatus.PARTIAL
    assert entry.review_count == 10
