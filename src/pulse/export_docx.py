"""Export pulse reports to DOCX."""

from __future__ import annotations

import io
from pathlib import Path

from docx import Document
from docx.shared import Pt, RGBColor

from pulse.models import PulseReport
from pulse.paths import report_path, week_reports_dir
from pulse.rendering.pipeline import load_report


def report_to_docx(report: PulseReport) -> bytes:
    """Build a DOCX byte stream from a ``PulseReport``."""
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    title = doc.add_heading(report.section_heading, level=0)
    title.runs[0].font.color.rgb = RGBColor(0x00, 0x66, 0x4F)

    meta = report.metadata
    doc.add_paragraph(
        f"Period: Last {meta.window_weeks} weeks of Google Play reviews  |  "
        f"Reviews analyzed: {meta.review_count:,}  |  "
        f"Themes: {meta.theme_count}"
    )

    section = None
    for line in report.doc_content.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped == report.section_heading:
            continue
        lower = stripped.lower()
        if lower in {
            "top themes",
            "real user quotes",
            "action ideas",
            "who this helps",
            "period covered:",
            f"reviews analyzed: {meta.review_count:,}".lower(),
        } or lower.startswith("period covered:") or lower.startswith("reviews analyzed:") or lower.startswith("generated:"):
            if lower.startswith("period covered:") or lower.startswith("reviews analyzed:") or lower.startswith("generated:"):
                doc.add_paragraph(stripped)
                continue
            section = stripped
            doc.add_heading(stripped, level=1)
            continue
        if stripped.startswith("- "):
            doc.add_paragraph(stripped[2:], style="List Bullet")
        else:
            doc.add_paragraph(stripped)

    doc.add_page_break()
    doc.add_heading("Email Teaser Preview", level=1)
    doc.add_paragraph(report.email.subject)
    for line in report.email.text_body.splitlines():
        if line.strip():
            doc.add_paragraph(line.strip())

    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def export_report_docx(iso_week: str, *, save: bool = True) -> tuple[bytes, Path]:
    """Load report for ``iso_week``, optionally persist ``report.docx``, return bytes + path."""
    report = load_report(iso_week)
    payload = report_to_docx(report)
    out_path = week_reports_dir(iso_week) / "report.docx"
    if save:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(payload)
    return payload, out_path


def docx_filename(iso_week: str) -> str:
    return f"Groww-Pulse-{iso_week}.docx"
