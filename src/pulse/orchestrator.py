"""End-to-end run coordinator (Phase 4)."""

from __future__ import annotations

import logging
from enum import Enum

from pydantic import BaseModel

from pulse.analysis.pipeline import AnalysisError, analyze, reviews_from_bundle
from pulse.config import PulseConfig, load_config
from pulse.ingestion.google_play import IngestionError, fetch_reviews
from pulse.ledger.runs import (
    RunLedgerEntry,
    RunStatus,
    complete_run,
    fail_run,
    load_entry,
    should_short_circuit,
    start_run,
)
from pulse.models import PulseReport
from pulse.paths import ensure_data_dirs
from pulse.rendering.pipeline import RenderError, load_analysis, render_and_save

logger = logging.getLogger(__name__)


class RunMode(str, Enum):
    LIVE = "live"
    DRY_RUN = "dry-run"
    DRAFT_EMAIL_ONLY = "draft-email-only"


class RunResult(BaseModel):
    iso_week: str
    mode: RunMode
    report: PulseReport | None = None
    ledger: RunLedgerEntry | None = None
    short_circuited: bool = False


class OrchestrationError(Exception):
    """Raised when the orchestrator cannot complete a run."""


class DeliveryNotImplementedError(OrchestrationError):
    """Raised when a live delivery mode is requested before Phase 7."""


def _run_layer2(
    iso_week: str,
    config: PulseConfig,
    *,
    skip_fetch: bool = False,
    force_recompute: bool = False,
) -> tuple[PulseReport, int, int]:
    """Fetch → analyze → render. Returns report and (review_count, theme_count)."""
    if not skip_fetch:
        logger.info("Fetching Google Play reviews for %s", iso_week)
        fetch_reviews(config, reference_iso_week=iso_week)

    try:
        review_list = reviews_from_bundle(config)
    except FileNotFoundError as exc:
        raise OrchestrationError("No normalized reviews — fetch failed or cache missing") from exc

    logger.info("Analyzing %d reviews for %s", len(review_list), iso_week)
    analysis = analyze(
        iso_week,
        config,
        review_list,
        force_recompute=force_recompute,
        skip_llm=False,
    )
    if not analysis.themes:
        raise OrchestrationError("Analysis produced no themes — cannot render report")

    logger.info("Rendering report for %s", iso_week)
    report = render_and_save(analysis, config)
    return report, analysis.review_count, len(analysis.themes)


def _attempt_delivery(
    report: PulseReport,
    config: PulseConfig,
    mode: RunMode,
) -> None:
    """Layer 3 delivery — stubbed until Phase 7 (Docs Phase 5 + Mail Phase 6)."""
    if mode == RunMode.DRY_RUN:
        return

    raise DeliveryNotImplementedError(
        f"Delivery for mode={mode.value!r} is not implemented until Phase 7 "
        "(Docs Phase 5 + Mail Phase 6 on Railway MCP). Use --mode dry-run for Layer 2 only."
    )


def run_pulse(
    iso_week: str,
    config: PulseConfig | None = None,
    *,
    product: str = "groww",
    mode: RunMode | str = RunMode.LIVE,
    force: bool = False,
    force_recompute: bool = False,
    skip_fetch: bool = False,
    record_ledger: bool = True,
) -> RunResult:
    """
    Single entry point for a pulse run.

    Sequences Layer 2 (fetch → analyze → render) and gates Layer 3 delivery.
    Dry-run skips delivery and never short-circuits on prior ledger entries.
    """
    cfg = config or load_config()
    ensure_data_dirs()

    if product != "groww":
        raise OrchestrationError(f"Unsupported product: {product!r}")

    run_mode = RunMode(mode) if isinstance(mode, str) else mode
    existing = load_entry(iso_week)

    if should_short_circuit(existing, mode=run_mode.value, force=force):
        logger.info("Short-circuiting %s — prior run %s", iso_week, existing.status.value)
        return RunResult(
            iso_week=iso_week,
            mode=run_mode,
            ledger=existing,
            short_circuited=True,
        )

    entry: RunLedgerEntry | None = None
    if record_ledger:
        entry = start_run(product, iso_week, mode=run_mode.value)

    try:
        report, review_count, theme_count = _run_layer2(
            iso_week,
            cfg,
            skip_fetch=skip_fetch,
            force_recompute=force_recompute,
        )
    except (OrchestrationError, AnalysisError, RenderError, IngestionError) as exc:
        if entry is not None:
            entry = fail_run(entry, str(exc))
        raise OrchestrationError(str(exc)) from exc
    except Exception as exc:
        if entry is not None:
            entry = fail_run(entry, str(exc))
        raise

    delivery_error: DeliveryNotImplementedError | None = None
    try:
        _attempt_delivery(report, cfg, run_mode)
        final_status = RunStatus.COMPLETED
    except DeliveryNotImplementedError as exc:
        delivery_error = exc
        final_status = (
            RunStatus.COMPLETED
            if run_mode == RunMode.DRY_RUN
            else RunStatus.PARTIAL
        )

    if entry is not None:
        entry = complete_run(
            entry,
            review_count=review_count,
            theme_count=theme_count,
            status=final_status,
        )

    result = RunResult(
        iso_week=iso_week,
        mode=run_mode,
        report=report,
        ledger=entry,
        short_circuited=False,
    )

    if delivery_error is not None:
        raise OrchestrationError(str(delivery_error)) from delivery_error

    return result


def dry_run_pulse(
    iso_week: str,
    config: PulseConfig | None = None,
    *,
    render_only: bool = False,
    force_recompute: bool = False,
) -> RunResult:
    """
    Layer 2 only — no MCP calls, no ledger short-circuit.

    Skips Play fetch (use ``pulse fetch`` or ``pulse run`` for a full ingest).
    With ``render_only=True``, skips analyze and renders from existing analysis.json.
    """
    cfg = config or load_config()
    ensure_data_dirs()

    if render_only:
        analysis = load_analysis(iso_week)
        if not analysis.themes:
            raise OrchestrationError("Analysis produced no themes — cannot render report")
        report = render_and_save(analysis, cfg)
        entry = complete_run(
            start_run("groww", iso_week, mode=RunMode.DRY_RUN.value),
            review_count=analysis.review_count,
            theme_count=len(analysis.themes),
        )
        return RunResult(
            iso_week=iso_week,
            mode=RunMode.DRY_RUN,
            report=report,
            ledger=entry,
        )

    return run_pulse(
        iso_week,
        cfg,
        mode=RunMode.DRY_RUN,
        force=True,
        force_recompute=force_recompute,
        skip_fetch=True,
        record_ledger=True,
    )


def backfill_pulse(
    from_week: str,
    to_week: str,
    config: PulseConfig | None = None,
    *,
    product: str = "groww",
    mode: RunMode | str = RunMode.DRY_RUN,
    force: bool = False,
    force_recompute: bool = False,
    skip_fetch: bool = True,
) -> list[RunResult]:
    """Run pulse sequentially for each ISO week in an inclusive range."""
    from pulse.iso_week import iter_iso_weeks

    cfg = config or load_config()
    results: list[RunResult] = []
    for iso_week in iter_iso_weeks(from_week, to_week):
        logger.info("Backfill: processing %s", iso_week)
        result = run_pulse(
            iso_week,
            cfg,
            product=product,
            mode=mode,
            force=force,
            force_recompute=force_recompute,
            skip_fetch=skip_fetch,
        )
        results.append(result)
    return results
