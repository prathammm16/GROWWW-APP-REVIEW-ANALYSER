"""Generate report + deliver Doc section + Gmail draft (UI / API entry point)."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from pulse.config import PulseConfig, load_config
from pulse.delivery.docs import DocAppendResult, DocsDeliveryError, append_report
from pulse.delivery.mail import MailDeliveryResult, MailDeliveryError, deliver_report_mail
from pulse.ledger.runs import (
    DocDeliveryRecord,
    EmailDeliveryRecord,
    RunStatus,
    complete_run,
    fail_run,
    start_run,
)
from pulse.orchestrator import OrchestrationError, dry_run_pulse
from pulse.paths import analysis_path, ensure_data_dirs
from pulse.rendering.pipeline import RenderError, render_from_disk

logger = logging.getLogger(__name__)


class GenerateResult(BaseModel):
    iso_week: str
    review_count: int = 0
    theme_count: int = 0
    doc: DocAppendResult | None = None
    mail: MailDeliveryResult | None = None
    doc_skipped: bool = False
    mail_skipped: bool = False
    errors: list[str] = Field(default_factory=list)
    status: str = "completed"


def _layer2_report(
    iso_week: str,
    config: PulseConfig,
    *,
    force_recompute: bool = False,
) -> tuple[Any, int, int]:
    """Analyze (or reuse cache) and render report.json."""
    if analysis_path(iso_week).is_file() and not force_recompute:
        logger.info("Reusing cached analysis for %s", iso_week)
        report = render_from_disk(iso_week, config)
    else:
        result = dry_run_pulse(
            iso_week,
            config,
            render_only=False,
            force_recompute=force_recompute,
        )
        if result.report is None:
            raise OrchestrationError("Report generation failed — no report produced")
        report = result.report
    return report, report.metadata.review_count, report.metadata.theme_count


def generate_and_deliver(
    iso_week: str,
    config: PulseConfig | None = None,
    *,
    force: bool = False,
    force_recompute: bool = False,
) -> GenerateResult:
    """
    Full Generate flow for the dashboard:

    1. Layer 2 — analyze (if needed) + render ``report.json``
    2. Layer 3 — append Google Doc section via Railway MCP
    3. Layer 3 — create Gmail draft teaser with Doc link
    """
    cfg = config or load_config()
    ensure_data_dirs()
    entry = start_run("groww", iso_week, mode="draft-email-only")
    errors: list[str] = []
    doc_result: DocAppendResult | None = None
    mail_result: MailDeliveryResult | None = None

    try:
        report, review_count, theme_count = _layer2_report(
            iso_week, cfg, force_recompute=force_recompute or force
        )
        _ = report  # report persisted by render pipeline

        try:
            doc_result = append_report(iso_week, config=cfg, force=force)
        except DocsDeliveryError as exc:
            errors.append(f"Docs: {exc}")
            fail_run(entry, "; ".join(errors))
            return GenerateResult(
                iso_week=iso_week,
                review_count=review_count,
                theme_count=theme_count,
                errors=errors,
                status="failed",
            )

        if doc_result.skipped_duplicate:
            logger.info("Doc append skipped (idempotent) for %s", iso_week)

        try:
            mail_result = deliver_report_mail(
                iso_week,
                config=cfg,
                section_link=doc_result.section_link,
                force=force,
            )
        except MailDeliveryError as exc:
            errors.append(f"Mail: {exc}")
            complete_run(
                entry,
                review_count=review_count,
                theme_count=theme_count,
                doc=DocDeliveryRecord(
                    document_id=doc_result.document_id,
                    section_heading=doc_result.section_heading,
                    section_link=doc_result.section_link,
                ),
                status=RunStatus.PARTIAL,
            )
            return GenerateResult(
                iso_week=iso_week,
                review_count=review_count,
                theme_count=theme_count,
                doc=doc_result,
                doc_skipped=doc_result.skipped_duplicate,
                errors=errors,
                status="partial",
            )

        complete_run(
            entry,
            review_count=review_count,
            theme_count=theme_count,
            doc=DocDeliveryRecord(
                document_id=doc_result.document_id,
                section_heading=doc_result.section_heading,
                section_link=doc_result.section_link,
            ),
            email=EmailDeliveryRecord(
                mode=mail_result.mode,
                draft_id=mail_result.draft_ids[0] if mail_result.draft_ids else "",
                message_id=mail_result.message_ids[0] if mail_result.message_ids else "",
                recipients=mail_result.recipients,
            ),
            status=RunStatus.COMPLETED,
        )

        return GenerateResult(
            iso_week=iso_week,
            review_count=review_count,
            theme_count=theme_count,
            doc=doc_result,
            mail=mail_result,
            doc_skipped=doc_result.skipped_duplicate,
            mail_skipped=mail_result.skipped_duplicate,
            status="completed",
        )

    except (OrchestrationError, RenderError, DocsDeliveryError, MailDeliveryError) as exc:
        fail_run(entry, str(exc))
        raise
    except Exception as exc:
        fail_run(entry, str(exc))
        raise OrchestrationError(str(exc)) from exc
