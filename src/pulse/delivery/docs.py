"""Google Docs delivery via hosted Railway MCP (Phase 5).

The production server is a FastAPI app (not MCP stdio):
https://github.com/prathammm16/GROWWW-APP-MCP-SERVER

Endpoints used:
  GET  /health         -> {"status": "ok"}
  POST /append_to_doc  -> {"doc_id", "content"} + X-API-Key in production
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

import httpx
from pydantic import BaseModel, Field

from pulse.config import (
    HostedMcpConfig,
    PulseConfig,
    google_doc_id,
    load_config,
    load_hosted_mcp_config,
    mcp_api_key,
)
from pulse.paths import docs_idempotency_path, ensure_data_dirs

logger = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 60.0


class DocsDeliveryError(Exception):
    """Raised when Google Docs delivery fails."""


class DocAppendResult(BaseModel):
    """Result of appending a weekly pulse section to Google Docs."""

    idempotency_key: str
    document_id: str
    section_heading: str
    section_link: str
    appended: bool = True
    skipped_duplicate: bool = False


class DocIdempotencyRecord(BaseModel):
    idempotency_key: str
    document_id: str
    section_heading: str
    section_link: str
    recorded_at: datetime


def build_section_link(document_id: str, section_heading: str = "") -> str:
    """
    Shareable Google Doc URL.

    The hosted server appends plain text only; heading deep links require a
    ``headingId`` from the Docs API. Until Phase 7 adds richer linking, return
    the document edit URL (optionally with a search fragment for the heading).
    """
    base = f"https://docs.google.com/document/d/{document_id}/edit"
    if not section_heading:
        return base
    fragment = section_heading.replace(" ", "+")
    return f"{base}#heading={fragment}"


def get_pulse_document_id(config: PulseConfig | None = None) -> str:
    """Return configured Google Doc ID for the pulse document."""
    doc_id = google_doc_id(config)
    if not doc_id:
        raise DocsDeliveryError(
            "Google Doc ID not set — add GOOGLE_DOC_ID to .env or "
            "delivery.document_id in groww.yaml "
            "(from https://docs.google.com/document/d/DOC_ID/edit)"
        )
    return doc_id


def check_health(
    mcp: HostedMcpConfig | None = None,
    *,
    client: httpx.Client | None = None,
) -> dict[str, str]:
    """Preflight: verify hosted MCP responds with ``{\"status\":\"ok\"}``."""
    settings = mcp or load_hosted_mcp_config()
    url = f"{settings.base_url}{settings.health_path}"

    owns_client = client is None
    http = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
    try:
        response = http.get(url)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("status") != "ok":
            raise DocsDeliveryError(f"Unexpected health response from {url}: {payload!r}")
        return {"status": "ok"}
    except httpx.HTTPError as exc:
        raise DocsDeliveryError(f"Health check failed for {url}: {exc}") from exc
    finally:
        if owns_client:
            http.close()


def _load_idempotency_store() -> dict[str, Any]:
    path = docs_idempotency_path()
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _save_idempotency_record(record: DocIdempotencyRecord) -> None:
    ensure_data_dirs()
    path = docs_idempotency_path()
    store = _load_idempotency_store()
    store[record.idempotency_key] = record.model_dump(mode="json")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(store, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def load_idempotency_record(idempotency_key: str) -> DocIdempotencyRecord | None:
    store = _load_idempotency_store()
    raw = store.get(idempotency_key)
    if not raw:
        return None
    return DocIdempotencyRecord.model_validate(raw)


def _request_headers() -> dict[str, str]:
    headers = {"Content-Type": "application/json"}
    api_key = mcp_api_key()
    if api_key:
        headers["X-API-Key"] = api_key
    return headers


def _append_to_doc_http(
    document_id: str,
    content: str,
    *,
    mcp: HostedMcpConfig,
    client: httpx.Client,
) -> dict[str, Any]:
    url = f"{mcp.base_url}{mcp.append_doc_path}"
    body = {"doc_id": document_id, "content": content}
    response = client.post(url, json=body, headers=_request_headers())
    if response.status_code == 401:
        raise DocsDeliveryError(
            "append_to_doc unauthorized — set PULSE_MCP_API_KEY to match Railway API_KEY"
        )
    if response.status_code >= 400:
        detail = response.text
        try:
            detail = response.json()
        except Exception:
            pass
        raise DocsDeliveryError(f"append_to_doc failed ({response.status_code}): {detail}")
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise DocsDeliveryError(f"Unexpected append_to_doc response: {payload!r}")
    return payload


def docs_get_or_create_pulse_doc(config: PulseConfig | None = None) -> str:
    """
    Return the configured pulse document ID.

    The hosted server has no separate get-or-create endpoint; set
    ``delivery.document_id`` in ``groww.yaml``.
    """
    return get_pulse_document_id(config)


def docs_get_section_link(
    document_id: str,
    section_heading: str,
) -> str:
    """Return a shareable Google Doc URL for the weekly section."""
    return build_section_link(document_id, section_heading)


def docs_append_pulse_section(
    *,
    idempotency_key: str,
    section_heading: str,
    doc_content: str,
    document_id: str | None = None,
    config: PulseConfig | None = None,
    force: bool = False,
    mcp: HostedMcpConfig | None = None,
    client: httpx.Client | None = None,
    skip_health_check: bool = False,
) -> DocAppendResult:
    """Architecture alias for :func:`append_pulse_section`."""
    return append_pulse_section(
        idempotency_key=idempotency_key,
        section_heading=section_heading,
        doc_content=doc_content,
        document_id=document_id,
        config=config,
        force=force,
        mcp=mcp,
        client=client,
        skip_health_check=skip_health_check,
    )


def append_pulse_section(
    *,
    idempotency_key: str,
    section_heading: str,
    doc_content: str,
    document_id: str | None = None,
    config: PulseConfig | None = None,
    force: bool = False,
    mcp: HostedMcpConfig | None = None,
    client: httpx.Client | None = None,
    skip_health_check: bool = False,
) -> DocAppendResult:
    """
    Append a weekly section to the pulse Google Doc via Railway MCP.

    Idempotency is enforced client-side (hosted server has no key store).
    """
    cfg = config or load_config()
    settings = mcp or load_hosted_mcp_config()
    doc_id = document_id or get_pulse_document_id(cfg)
    section_link = build_section_link(doc_id, section_heading)

    if not force:
        existing = load_idempotency_record(idempotency_key)
        if existing is not None:
            doc_id = document_id or get_pulse_document_id(cfg)
            section_link = build_section_link(doc_id, section_heading)
            logger.info("Skipping Doc append — idempotency key %s already recorded", idempotency_key)
            return DocAppendResult(
                idempotency_key=idempotency_key,
                document_id=doc_id,
                section_heading=section_heading,
                section_link=section_link,
                appended=False,
                skipped_duplicate=True,
            )

    owns_client = client is None
    http = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
    try:
        if not skip_health_check:
            check_health(settings, client=http)

        if not doc_content.endswith("\n"):
            doc_content = doc_content + "\n"

        _append_to_doc_http(doc_id, doc_content, mcp=settings, client=http)
    except DocsDeliveryError:
        raise
    except httpx.HTTPError as exc:
        raise DocsDeliveryError(f"HTTP error during Doc append: {exc}") from exc
    finally:
        if owns_client:
            http.close()

    _save_idempotency_record(
        DocIdempotencyRecord(
            idempotency_key=idempotency_key,
            document_id=doc_id,
            section_heading=section_heading,
            section_link=section_link,
            recorded_at=datetime.now(timezone.utc),
        )
    )

    return DocAppendResult(
        idempotency_key=idempotency_key,
        document_id=doc_id,
        section_heading=section_heading,
        section_link=section_link,
        appended=True,
        skipped_duplicate=False,
    )


def append_report(
    iso_week: str,
    *,
    config: PulseConfig | None = None,
    force: bool = False,
) -> DocAppendResult:
    """Load ``report.json`` for ``iso_week`` and append ``doc_content`` to Docs."""
    from pulse.rendering.pipeline import load_report

    report = load_report(iso_week)
    return append_pulse_section(
        idempotency_key=report.idempotency_key,
        section_heading=report.section_heading,
        doc_content=report.doc_content,
        config=config,
        force=force,
    )
