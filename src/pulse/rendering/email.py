"""HTML/text email teaser — bullets only, not the full report."""

from __future__ import annotations

from pulse.models import ReportEmail, Theme

SECTION_LINK_PLACEHOLDER = "{{section_link}}"
MAX_TEASER_THEMES = 5


def _one_line_context(summary: str, *, max_len: int = 120) -> str:
    """First sentence or truncated summary for email bullets."""
    text = summary.strip()
    if not text:
        return ""
    first = text.split(".")[0].strip()
    if not first:
        first = text
    if len(first) > max_len:
        return first[: max_len - 3].rstrip() + "..."
    return first if first.endswith(".") else f"{first}."


def theme_teaser_bullets(themes: list[Theme], *, max_bullets: int = MAX_TEASER_THEMES) -> list[str]:
    """3-5 theme headlines with one-line context (sorted by rank)."""
    ordered = sorted(themes, key=lambda t: t.rank)[:max_bullets]
    return [f"{theme.title} — {_one_line_context(theme.summary)}" for theme in ordered]


def build_email_teaser(
    themes: list[Theme],
    iso_week: str,
    *,
    display_name: str = "Groww",
    recipients: list[str] | None = None,
    max_bullets: int = MAX_TEASER_THEMES,
) -> ReportEmail:
    """
    Short email body for stakeholders.

    Contains theme bullet headlines + one-line context and a Doc link placeholder.
    Does not include quotes, actions, or the full report body.
    """
    bullets = theme_teaser_bullets(themes, max_bullets=max_bullets)
    subject = f"{display_name} Weekly Review Pulse — {iso_week}"

    text_lines = [f"{display_name} Weekly Review Pulse — {iso_week}", ""]
    text_lines.extend(f"- {b}" for b in bullets)
    text_lines.extend(["", f"Read full report: {SECTION_LINK_PLACEHOLDER}"])
    text_body = "\n".join(text_lines)

    html_items = "".join(f"<li>{bullet}</li>" for bullet in bullets)
    html_body = (
        f"<p><strong>{display_name} Weekly Review Pulse</strong> — {iso_week}</p>"
        f"<ul>{html_items}</ul>"
        f'<p><a href="{SECTION_LINK_PLACEHOLDER}">Read full report</a></p>'
    )

    return ReportEmail(
        subject=subject,
        html_body=html_body,
        text_body=text_body,
        recipients=list(recipients or []),
    )


def email_is_teaser_only(email: ReportEmail, full_markdown: str) -> bool:
    """True when email body is shorter than the canonical report (sanity check)."""
    return len(email.text_body) < len(full_markdown) / 2
