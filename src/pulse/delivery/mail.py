"""Gmail delivery via hosted Railway MCP (Phase 6).

The production server is a FastAPI app (not MCP stdio):
https://github.com/prathammm16/GROWWW-APP-MCP-SERVER

Endpoints used:
  GET  /health              -> {"status": "ok"}
  POST /create_email_draft  -> {"to", "subject", "body", "html_body"?} + X-API-Key
  POST /send_email          -> {"to", "subject", "body", "html_body"?} + X-API-Key (when enabled on Railway)

Hosted MCP currently exposes draft creation only; send is wired here for when the
server adds ``/send_email``. Idempotency is enforced client-side via
``data/delivery/mail_idempotency.json``.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from pydantic import BaseModel, Field

from pulse.config import (
    EmailMode,
    HostedMcpConfig,
    PulseConfig,
    email_mode as resolve_email_mode,
    google_doc_id,
    load_config,
    load_hosted_mcp_config,
    mail_recipients,
    mcp_api_key,
)
from pulse.delivery.docs import build_section_link, check_health as docs_check_health
from pulse.delivery.docs import load_idempotency_record as load_docs_idempotency_record
from pulse.models import ReportEmail
from pulse.paths import ensure_data_dirs, mail_idempotency_path
from pulse.rendering.email import SECTION_LINK_PLACEHOLDER

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 60.0


class MailDeliveryError(Exception):
    """Raised when Gmail delivery fails."""


class MailDeliveryResult(BaseModel):
    """Result of delivering a weekly pulse teaser email (draft or send)."""

    idempotency_key: str
    mode: str
    recipients: list[str]
    draft_ids: list[str] = Field(default_factory=list)
    message_ids: list[str] = Field(default_factory=list)
    section_link: str = ""
    created: bool = True
    skipped_duplicate: bool = False


# Backward-compatible alias
MailDraftResult = MailDeliveryResult


class MailIdempotencyRecord(BaseModel):
    idempotency_key: str
    mode: str
    recipients: list[str]
    draft_ids: list[str] = Field(default_factory=list)
    message_ids: list[str] = Field(default_factory=list)
    section_link: str = ""
    recorded_at: datetime


def inject_section_link(email: ReportEmail, section_link: str) -> ReportEmail:
    """Replace ``{{section_link}}`` in teaser subject/bodies."""
    return email.model_copy(
        update={
            "text_body": email.text_body.replace(SECTION_LINK_PLACEHOLDER, section_link),
            "html_body": email.html_body.replace(SECTION_LINK_PLACEHOLDER, section_link),
        }
    )


def _plain_text_body(email: ReportEmail) -> str:
    """Plain-text teaser body for MCP ``body`` field."""
    return email.text_body.strip()


def _html_body(email: ReportEmail) -> str:
    """HTML teaser body for MCP ``html_body`` field (Gmail renders this in drafts)."""
    return email.html_body.strip()


def _mail_payload(email: ReportEmail) -> tuple[str, str]:
    """Return (plain, html) bodies; fail if both are empty."""
    plain = _plain_text_body(email)
    html = _html_body(email)
    if not plain and not html:
        raise MailDeliveryError(
            "Email teaser body is empty — run `pulse dry-run` to regenerate report.json"
        )
    return plain, html


def _extract_delivery_ids(payload: dict[str, Any]) -> tuple[str, str]:
    """Parse Gmail API draft/send response from MCP ``result`` field."""
    result = payload.get("result") if isinstance(payload, dict) else None
    if not isinstance(result, dict):
        return "", ""
    draft_id = str(result.get("id", "") or "")
    message = result.get("message")
    message_id = ""
    if isinstance(message, dict):
        message_id = str(message.get("id", "") or "")
    elif result.get("messageId"):
        message_id = str(result["messageId"])
    return draft_id, message_id


def _load_idempotency_store() -> dict[str, Any]:
    path = mail_idempotency_path()
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_idempotency_record(record: MailIdempotencyRecord) -> None:
    ensure_data_dirs()
    path = mail_idempotency_path()
    store = _load_idempotency_store()
    store[record.idempotency_key] = record.model_dump(mode="json")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_mail_idempotency_record(idempotency_key: str) -> MailIdempotencyRecord | None:
    store = _load_idempotency_store()
    raw = store.get(idempotency_key)
    if not raw:
        return None
    return MailIdempotencyRecord.model_validate(raw)


def gmail_get_message(idempotency_key: str) -> dict[str, Any]:
    """
    Return stored delivery metadata for audit (client-side ledger).

    The hosted MCP has no get-message HTTP route; metadata comes from the
    idempotency store written after draft/send.
    """
    record = load_mail_idempotency_record(idempotency_key)
    if record is None:
        raise MailDeliveryError(f"No mail delivery record for idempotency key {idempotency_key!r}")
    return {
        "idempotency_key": record.idempotency_key,
        "mode": record.mode,
        "recipients": record.recipients,
        "draft_ids": record.draft_ids,
        "message_ids": record.message_ids,
        "section_link": record.section_link,
        "recorded_at": record.recorded_at.isoformat(),
    }


def _request_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    api_key = mcp_api_key()
    if api_key:
        headers["X-API-Key"] = api_key
    return headers


def _post_mail_http(
    path: str,
    to: str,
    subject: str,
    body: str,
    *,
    html_body: str = "",
    operation: str,
    mcp: HostedMcpConfig,
    client: httpx.Client,
) -> dict[str, Any]:
    url = f"{mcp.base_url}{path}"
    payload: dict[str, str] = {"to": to, "subject": subject, "body": body}
    if html_body.strip():
        payload["html_body"] = html_body
    response = client.post(
        url,
        json=payload,
        headers=_request_headers(),
    )
    if response.status_code == 401:
        raise MailDeliveryError(
            f"{operation} unauthorized — set PULSE_MCP_API_KEY to match Railway API_KEY"
        )
    if response.status_code == 404 and operation == "send_email":
        raise MailDeliveryError(
            "send_email is not available on the hosted MCP server — "
            "set PULSE_EMAIL_MODE=draft in .env or add /send_email to GROWWW-APP-MCP-SERVER"
        )
    if response.status_code >= 400:
        detail = response.text
        try:
            detail = response.json()
        except Exception:
            pass
        raise MailDeliveryError(f"{operation} failed ({response.status_code}): {detail}")
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise MailDeliveryError(f"Unexpected {operation} response: {payload!r}")
    return payload


def _create_draft_http(
    to: str,
    subject: str,
    body: str,
    *,
    html_body: str = "",
    mcp: HostedMcpConfig,
    client: httpx.Client,
) -> dict[str, Any]:
    return _post_mail_http(
        mcp.create_draft_path,
        to,
        subject,
        body,
        html_body=html_body,
        operation="create_email_draft",
        mcp=mcp,
        client=client,
    )


def _send_email_http(
    to: str,
    subject: str,
    body: str,
    *,
    html_body: str = "",
    mcp: HostedMcpConfig,
    client: httpx.Client,
) -> dict[str, Any]:
    return _post_mail_http(
        mcp.send_email_path,
        to,
        subject,
        body,
        html_body=html_body,
        operation="send_email",
        mcp=mcp,
        client=client,
    )


def gmail_create_draft(
    *,
    to: str,
    subject: str,
    text_body: str,
    html_body: str = "",
    mcp: HostedMcpConfig | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """
    Create a single Gmail draft via Railway MCP.

    ``html_body`` is sent to Railway MCP when provided (multipart draft in Gmail).
    """
    settings = mcp or load_hosted_mcp_config()
    owns_client = client is None
    http = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
    try:
        return _create_draft_http(
            to,
            subject,
            text_body,
            html_body=html_body,
            mcp=settings,
            client=http,
        )
    finally:
        if owns_client:
            http.close()


def gmail_send_message(
    *,
    idempotency_key: str,
    to: str,
    subject: str,
    text_body: str,
    html_body: str = "",
    mcp: HostedMcpConfig | None = None,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Send a single Gmail message via Railway MCP (idempotent at orchestrator level)."""
    _ = idempotency_key
    settings = mcp or load_hosted_mcp_config()
    owns_client = client is None
    http = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
    try:
        return _send_email_http(
            to,
            subject,
            text_body,
            html_body=html_body,
            mcp=settings,
            client=http,
        )
    finally:
        if owns_client:
            http.close()


def resolve_section_link(
    idempotency_key: str,
    *,
    section_link: str | None = None,
    section_heading: str | None = None,
    config: PulseConfig | None = None,
) -> str:
    """Section link from override, configured Doc ID + heading, or idempotency store."""
    if section_link and section_link.strip():
        return section_link.strip()

    cfg = config or load_config()
    doc_id = google_doc_id(cfg)
    heading = (section_heading or "").strip()

    if doc_id:
        if not heading:
            doc_record = load_docs_idempotency_record(idempotency_key)
            if doc_record is not None:
                heading = doc_record.section_heading.strip()
        if not heading:
            raise MailDeliveryError(
                "section_heading required — run `pulse deliver-doc` first or pass --section-link"
            )
        link = build_section_link(doc_id, heading)
        doc_record = load_docs_idempotency_record(idempotency_key)
        if doc_record is not None and doc_record.document_id != doc_id:
            logger.warning(
                "Rebuilding section link using configured Doc ID %s (store had %s)",
                doc_id,
                doc_record.document_id,
            )
        return link

    doc_record = load_docs_idempotency_record(idempotency_key)
    if doc_record is not None and doc_record.section_link:
        return doc_record.section_link
    raise MailDeliveryError(
        "section_link required — set GOOGLE_DOC_ID in .env, run `pulse deliver-doc`, "
        "or pass --section-link"
    )


def deliver_pulse_mail(
    *,
    idempotency_key: str,
    email: ReportEmail,
    section_link: str,
    config: PulseConfig | None = None,
    force: bool = False,
    mcp: HostedMcpConfig | None = None,
    client: httpx.Client | None = None,
    skip_health_check: bool = False,
) -> MailDeliveryResult:
    """
    Deliver weekly pulse teaser email via Railway MCP (draft or send).

    Idempotency is enforced client-side. Respects ``email_mode`` from config/env.
    """
    cfg = config or load_config()
    settings = mcp or load_hosted_mcp_config()
    recipients = mail_recipients(cfg)
    if not recipients:
        recipients = [r.strip() for r in email.recipients if r and r.strip()]
    if not recipients:
        raise MailDeliveryError(
            "No email recipients — set PULSE_EMAIL_TO in .env or "
            "delivery.email_recipients in groww.yaml"
        )

    mode_setting = resolve_email_mode(cfg)
    mode = mode_setting.value

    if not force:
        existing = load_mail_idempotency_record(idempotency_key)
        if existing is not None:
            logger.info("Skipping mail delivery — idempotency key %s already recorded", idempotency_key)
            return MailDeliveryResult(
                idempotency_key=idempotency_key,
                mode=existing.mode,
                recipients=existing.recipients,
                draft_ids=existing.draft_ids,
                message_ids=existing.message_ids,
                section_link=existing.section_link,
                created=False,
                skipped_duplicate=True,
            )

    filled = inject_section_link(email, section_link)
    body, html_body = _mail_payload(filled)
    send_fn = _send_email_http if mode_setting == EmailMode.SEND else _create_draft_http

    owns_client = client is None
    http = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
    draft_ids: list[str] = []
    message_ids: list[str] = []
    try:
        if not skip_health_check:
            docs_check_health(settings, client=http)

        for recipient in recipients:
            payload = send_fn(
                recipient,
                filled.subject,
                body,
                html_body=html_body,
                mcp=settings,
                client=http,
            )
            draft_id, message_id = _extract_delivery_ids(payload)
            if draft_id:
                draft_ids.append(draft_id)
            if message_id:
                message_ids.append(message_id)
    except MailDeliveryError:
        raise
    except httpx.HTTPError as exc:
        raise MailDeliveryError(f"HTTP error during mail delivery: {exc}") from exc
    finally:
        if owns_client:
            http.close()

    _save_idempotency_record(
        MailIdempotencyRecord(
            idempotency_key=idempotency_key,
            mode=mode,
            recipients=recipients,
            draft_ids=draft_ids,
            message_ids=message_ids,
            section_link=section_link,
            recorded_at=datetime.now(timezone.utc),
        )
    )

    return MailDeliveryResult(
        idempotency_key=idempotency_key,
        mode=mode,
        recipients=recipients,
        draft_ids=draft_ids,
        message_ids=message_ids,
        section_link=section_link,
        created=True,
        skipped_duplicate=False,
    )


def create_pulse_draft(
    *,
    idempotency_key: str,
    email: ReportEmail,
    section_link: str,
    config: PulseConfig | None = None,
    force: bool = False,
    mcp: HostedMcpConfig | None = None,
    client: httpx.Client | None = None,
    skip_health_check: bool = False,
) -> MailDeliveryResult:
    """Architecture alias for draft delivery via :func:`deliver_pulse_mail`."""
    return deliver_pulse_mail(
        idempotency_key=idempotency_key,
        email=email,
        section_link=section_link,
        config=config,
        force=force,
        mcp=mcp,
        client=client,
        skip_health_check=skip_health_check,
    )


def deliver_report_mail(
    iso_week: str,
    *,
    config: PulseConfig | None = None,
    section_link: str | None = None,
    force: bool = False,
    skip_health_check: bool = False,
) -> MailDeliveryResult:
    """Load ``report.json`` and deliver Gmail teaser(s) with Doc section link."""
    from pulse.rendering.pipeline import load_report

    report = load_report(iso_week)
    link = resolve_section_link(
        report.idempotency_key,
        section_link=section_link,
        section_heading=report.section_heading,
        config=config,
    )
    return deliver_pulse_mail(
        idempotency_key=report.idempotency_key,
        email=report.email,
        section_link=link,
        config=config,
        force=force,
        skip_health_check=skip_health_check,
    )
