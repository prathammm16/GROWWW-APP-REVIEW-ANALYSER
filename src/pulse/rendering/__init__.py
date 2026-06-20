"""Report rendering (Phase 3)."""

from pulse.rendering.email import build_email_teaser, email_is_teaser_only, theme_teaser_bullets
from pulse.rendering.pipeline import dry_run, load_analysis, load_report, render_and_save, render_from_disk, save_report
from pulse.rendering.report import build_doc_content, build_markdown, render_report

__all__ = [
    "build_doc_content",
    "build_markdown",
    "build_email_teaser",
    "dry_run",
    "email_is_teaser_only",
    "load_analysis",
    "load_report",
    "render_and_save",
    "render_from_disk",
    "render_report",
    "save_report",
    "theme_teaser_bullets",
]
