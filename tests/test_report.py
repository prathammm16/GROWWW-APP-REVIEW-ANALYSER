"""Tests for Phase 3 report rendering."""

from __future__ import annotations

import json

from pulse.config import load_config
from pulse.iso_week import format_section_heading
from pulse.models import (
    AnalysisResult,
    Cluster,
    ClusterMember,
    ClusterResult,
    Theme,
    ThemeQuote,
)
from pulse.rendering.email import build_email_teaser, email_is_teaser_only, theme_teaser_bullets
from pulse.rendering.pipeline import dry_run, render_and_save
from pulse.rendering.report import render_report


def _sample_analysis(iso_week: str = "2026-W25") -> AnalysisResult:
    themes = [
        Theme(
            cluster_id=i,
            rank=i,
            title=f"Theme {i}",
            summary=f"Summary sentence for theme {i}. Extra detail not for email.",
            quotes=[
                ThemeQuote(text=f"quote {i}", source_review_index=i, validated=True)
            ],
            actions=[f"Action {i}"],
        )
        for i in range(6)
    ]
    members = [
        ClusterMember(review_index=0, review_id="r-0", rating=1, text="withdrawal takes too long"),
        ClusterMember(review_index=1, review_id="r-1", rating=2, text="support never responds"),
    ]
    cluster = Cluster(
        cluster_id=0,
        label=1,
        members=members,
        size=2,
        avg_rating=1.5,
        low_star_fraction=1.0,
        rank_score=0.9,
    )
    return AnalysisResult(
        iso_week=iso_week,
        review_count=100,
        themes=themes,
        clusters=ClusterResult(
            iso_week=iso_week,
            review_count=100,
            clusters=[cluster],
            noise_count=0,
            used_fallback=False,
            content_hash="abc",
        ),
        tokens_used=500,
        groq_requests=1,
    )


def test_doc_content_is_plain_text():
    cfg = load_config()
    analysis = _sample_analysis()
    analysis = analysis.model_copy(update={"themes": analysis.themes[:1]})
    report = render_report(analysis, cfg, window_weeks=10)

    assert report.doc_content
    assert "##" not in report.doc_content
    assert "**" not in report.doc_content
    assert report.section_heading in report.doc_content
    assert "Top themes" in report.doc_content
    assert "- Theme 0" in report.doc_content


def test_format_section_heading():
    heading = format_section_heading("2026-W25")
    assert heading.startswith("2026-W25 —")
    assert "Jun" in heading


def test_render_report_structure():
    cfg = load_config()
    analysis = _sample_analysis()
    report = render_report(analysis, cfg, window_weeks=10)

    assert report.idempotency_key == "groww:2026-W25"
    assert report.section_heading == format_section_heading("2026-W25")
    assert report.metadata.review_count == 100
    assert report.metadata.theme_count == 6
    assert "Theme 0" in report.markdown
    assert "Who this helps" in report.markdown
    assert "Theme 0" in report.doc_content
    assert "**" not in report.doc_content
    assert report.doc_content.startswith("2026-W25 —")
    assert "{{section_link}}" in report.email.text_body
    assert email_is_teaser_only(report.email, report.markdown)
    assert "Action ideas" not in report.email.text_body
    assert "Real user quotes" not in report.email.html_body


def test_email_teaser_caps_at_five_bullets():
    analysis = _sample_analysis()
    bullets = theme_teaser_bullets(analysis.themes, max_bullets=5)
    assert len(bullets) == 5
    email = build_email_teaser(analysis.themes, "2026-W25", max_bullets=5)
    assert email.subject == "Groww Weekly Review Pulse — 2026-W25"
    assert "Theme 4" in email.text_body
    assert "Theme 5" not in email.text_body


def test_dry_run_render_only(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    cfg = load_config()
    analysis = _sample_analysis()
    analysis = analysis.model_copy(update={"themes": analysis.themes[:1]})
    analysis.themes[0] = analysis.themes[0].model_copy(
        update={"title": "Withdrawal delays", "summary": "Users report slow payouts."}
    )

    from pulse.paths import analysis_dir

    out = analysis_dir("2026-W25")
    out.mkdir(parents=True)
    (out / "analysis.json").write_text(
        json.dumps(analysis.model_dump(mode="json"), indent=2),
        encoding="utf-8",
    )

    report = dry_run("2026-W25", cfg, render_only=True)

    from pulse.paths import report_markdown_path, report_path

    assert report_path("2026-W25").is_file()
    assert report_markdown_path("2026-W25").is_file()
    assert "Withdrawal delays" in report.markdown


def test_render_and_save_writes_files(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    cfg = load_config()
    analysis = _sample_analysis()
    analysis = analysis.model_copy(update={"themes": analysis.themes[:1]})

    report = render_and_save(analysis, cfg, window_weeks=10)

    from pulse.paths import report_markdown_path, report_path

    assert report_path("2026-W25").is_file()
    assert report_markdown_path("2026-W25").is_file()
    assert report.metadata.theme_count == 1
