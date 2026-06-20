"""Build plain-text Doc sections and local markdown from analysis output."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pulse.config import PulseConfig
from pulse.iso_week import format_section_heading
from pulse.models import AnalysisResult, PulseReport, ReportMetadata, Theme
from pulse.rendering.email import build_email_teaser

WHO_THIS_HELPS = {
    "Product": "Prioritize roadmap items from recurring themes and validated user quotes.",
    "Support": "Spot repeating complaints and prepare macro-responses for high-volume issues.",
    "Leadership": "Weekly health snapshot of Groww Google Play sentiment without manual review mining.",
}


def _format_generated_at() -> str:
    now_utc = datetime.now(timezone.utc)
    ist = now_utc + timedelta(hours=5, minutes=30)
    return ist.strftime("%Y-%m-%d %H:%M IST")


def _theme_lines(themes: list[Theme], *, markdown: bool) -> list[str]:
    if markdown:
        return [f"**{t.title}** — {t.summary}" for t in themes]
    return [f"{t.title} — {t.summary}" for t in themes]


def _quote_lines(themes: list[Theme]) -> list[str]:
    quotes: list[str] = []
    for theme in themes:
        for quote in theme.quotes:
            if quote.validated and quote.text not in quotes:
                quotes.append(f'"{quote.text}"')
    return quotes


def _action_lines(themes: list[Theme], *, markdown: bool) -> list[str]:
    actions: list[str] = []
    for theme in themes:
        for action in theme.actions:
            line = (
                f"**{theme.title}** — {action}"
                if markdown
                else f"{theme.title} — {action}"
            )
            if line not in actions:
                actions.append(line)
    return actions


def _who_helps_lines() -> list[str]:
    return [f"{role}: {text}" for role, text in WHO_THIS_HELPS.items()]


def _build_body_lines(
    analysis: AnalysisResult,
    *,
    window_weeks: int,
    markdown: bool,
) -> list[str]:
    heading = format_section_heading(analysis.iso_week)
    if markdown:
        lines: list[str] = [f"## {heading}", ""]
        meta = [
            f"**Period covered:** Last {window_weeks} weeks of Google Play reviews",
            f"**Reviews analyzed:** {analysis.review_count:,}",
            f"**Generated:** {_format_generated_at()}",
        ]
        lines.extend(meta)
        lines.append("")
        section = lambda title: [f"### {title}", ""]
    else:
        lines = [heading, ""]
        lines.extend(
            [
                f"Period covered: Last {window_weeks} weeks of Google Play reviews",
                f"Reviews analyzed: {analysis.review_count:,}",
                f"Generated: {_format_generated_at()}",
                "",
            ]
        )
        section = lambda title: [title, ""]

    lines.extend(section("Top themes"))
    lines.extend(f"- {item}" for item in _theme_lines(analysis.themes, markdown=markdown))

    lines.extend(section("Real user quotes"))
    lines.extend(f"- {item}" for item in _quote_lines(analysis.themes))

    lines.extend(section("Action ideas"))
    lines.extend(f"- {item}" for item in _action_lines(analysis.themes, markdown=markdown))

    lines.extend(section("Who this helps"))
    lines.extend(f"- {item}" for item in _who_helps_lines())

    return lines


def build_doc_content(
    analysis: AnalysisResult,
    config: PulseConfig,
    *,
    window_weeks: int,
) -> str:
    """Plain text appended to Google Docs (no rich formatting)."""
    lines = _build_body_lines(analysis, window_weeks=window_weeks, markdown=False)
    return "\n".join(lines).strip() + "\n"


def build_markdown(
    analysis: AnalysisResult,
    config: PulseConfig,
    *,
    window_weeks: int,
) -> str:
    """Markdown variant for local report.md preview."""
    lines = _build_body_lines(analysis, window_weeks=window_weeks, markdown=True)
    return "\n".join(lines).strip() + "\n"


def render_report(
    analysis: AnalysisResult,
    config: PulseConfig,
    *,
    window_weeks: int | None = None,
) -> PulseReport:
    """Transform Phase 2 analysis into a PulseReport artifact."""
    weeks = window_weeks if window_weeks is not None else config.review_window_weeks
    section_heading = format_section_heading(analysis.iso_week)
    doc_content = build_doc_content(analysis, config, window_weeks=weeks)
    markdown = build_markdown(analysis, config, window_weeks=weeks)
    email = build_email_teaser(
        analysis.themes,
        analysis.iso_week,
        display_name=config.display_name,
        recipients=list(config.delivery.email_recipients),
        max_bullets=min(config.analysis.top_themes, 5),
    )

    return PulseReport(
        idempotency_key=f"{config.product}:{analysis.iso_week}",
        iso_week=analysis.iso_week,
        section_heading=section_heading,
        doc_content=doc_content,
        markdown=markdown,
        email=email,
        metadata=ReportMetadata(
            review_count=analysis.review_count,
            theme_count=len(analysis.themes),
            window_weeks=weeks,
            generated_at=datetime.now(timezone.utc),
            display_name=config.display_name,
            embedding_model=config.analysis.embedding_model,
            llm_model=config.analysis.llm_model,
            tokens_used=analysis.tokens_used,
            groq_requests=analysis.groq_requests,
            used_cluster_fallback=analysis.clusters.used_fallback,
        ),
    )
