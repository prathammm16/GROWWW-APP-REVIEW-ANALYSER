"""Phase 3 rendering orchestration and dry-run entry point."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from pulse.config import PulseConfig, load_config
from pulse.ingestion.google_play import load_reviews
from pulse.models import AnalysisResult, PulseReport
from pulse.paths import analysis_path, ensure_data_dirs, report_markdown_path, report_path
from pulse.rendering.report import render_report

logger = logging.getLogger(__name__)


class RenderError(Exception):
    """Raised when report rendering fails."""


def load_analysis(iso_week: str) -> AnalysisResult:
    path = analysis_path(iso_week)
    if not path.is_file():
        raise FileNotFoundError(f"No analysis at {path} — run `pulse analyze` first")
    return AnalysisResult.model_validate_json(path.read_text(encoding="utf-8"))


def load_report(iso_week: str) -> PulseReport:
    path = report_path(iso_week)
    if not path.is_file():
        raise FileNotFoundError(f"No report at {path} — run `pulse report` or `pulse dry-run` first")
    return PulseReport.model_validate_json(path.read_text(encoding="utf-8"))


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    tmp.replace(path)


def save_report(report: PulseReport, iso_week: str) -> tuple[Path, Path]:
    """Write report.json and report.md; return both paths."""
    json_path = report_path(iso_week)
    md_path = report_markdown_path(iso_week)
    payload = report.model_dump(mode="json")
    _atomic_write(json_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    _atomic_write(md_path, report.markdown)
    logger.info("Saved report to %s and %s", json_path, md_path)
    return json_path, md_path


def render_and_save(
    analysis: AnalysisResult,
    config: PulseConfig | None = None,
    *,
    window_weeks: int | None = None,
) -> PulseReport:
    cfg = config or load_config()
    ensure_data_dirs()

    if window_weeks is None:
        try:
            window_weeks = load_reviews().window_weeks
        except FileNotFoundError:
            window_weeks = cfg.review_window_weeks

    report = render_report(analysis, cfg, window_weeks=window_weeks)
    save_report(report, analysis.iso_week)
    return report


def render_from_disk(iso_week: str, config: PulseConfig | None = None) -> PulseReport:
    """Load analysis.json and write report artifacts."""
    analysis = load_analysis(iso_week)
    return render_and_save(analysis, config)


def dry_run(
    iso_week: str,
    config: PulseConfig | None = None,
    *,
    render_only: bool = False,
    force_recompute: bool = False,
) -> PulseReport:
    """
    Phase 2 + 3 without MCP delivery.

    By default runs analyze then render. With ``render_only=True``, skips analysis
    and renders from existing ``analysis.json``.
    """
    cfg = config or load_config()
    ensure_data_dirs()

    if render_only:
        analysis = load_analysis(iso_week)
    else:
        from pulse.analysis.pipeline import analyze, reviews_from_bundle

        try:
            review_list = reviews_from_bundle(cfg)
        except FileNotFoundError as exc:
            raise RenderError("No normalized reviews — run `pulse fetch` first") from exc
        analysis = analyze(
            iso_week,
            cfg,
            review_list,
            force_recompute=force_recompute,
            skip_llm=False,
        )
        if not analysis.themes:
            raise RenderError("Analysis produced no themes — cannot render report")

    return render_and_save(analysis, cfg)
