"""Tests for DOCX export."""

from __future__ import annotations

from pulse.export_docx import docx_filename, report_to_docx
from pulse.rendering.pipeline import load_report


def test_report_to_docx_bytes():
    report = load_report("2026-W25")
    payload = report_to_docx(report)
    assert payload[:2] == b"PK"  # ZIP/DOCX magic
    assert len(payload) > 1000


def test_docx_filename():
    assert docx_filename("2026-W25") == "Groww-Pulse-2026-W25.docx"
