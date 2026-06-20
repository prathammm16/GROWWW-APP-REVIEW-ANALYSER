"""Phase 5 tests — Google Docs delivery client."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pulse.config import HostedMcpConfig, PulseConfig, load_config
from pulse.delivery.docs import (
    DocsDeliveryError,
    append_pulse_section,
    build_section_link,
    check_health,
    get_pulse_document_id,
    load_idempotency_record,
)
from pulse.paths import docs_idempotency_path


@pytest.fixture
def mcp_settings() -> HostedMcpConfig:
    return HostedMcpConfig(base_url="https://mcp.test")


@pytest.fixture
def groww_config() -> PulseConfig:
    cfg = load_config()
    return cfg.model_copy(
        update={"delivery": cfg.delivery.model_copy(update={"document_id": "test-doc-123"})}
    )


def test_build_section_link():
    link = build_section_link("abc123", "2026-W25 — 15 Jun to 21 Jun 2026")
    assert link.startswith("https://docs.google.com/document/d/abc123/edit")
    assert "2026-W25" in link


def test_get_pulse_document_id_missing(monkeypatch):
    cfg = load_config()
    cfg = cfg.model_copy(update={"delivery": cfg.delivery.model_copy(update={"document_id": ""})})
    monkeypatch.delenv("GOOGLE_DOC_ID", raising=False)
    with pytest.raises(DocsDeliveryError, match="Google Doc ID"):
        get_pulse_document_id(cfg)


def test_get_pulse_document_id_from_env(monkeypatch, groww_config):
    monkeypatch.setenv("GOOGLE_DOC_ID", "env-doc-456")
    assert get_pulse_document_id(groww_config) == "env-doc-456"


def test_get_pulse_document_id(groww_config):
    assert get_pulse_document_id(groww_config) == "test-doc-123"


def test_check_health_ok(mcp_settings):
    response = MagicMock()
    response.json.return_value = {"status": "ok"}
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.get.return_value = response

    assert check_health(mcp_settings, client=client) == {"status": "ok"}
    client.get.assert_called_once_with("https://mcp.test/health")


def test_check_health_bad_status(mcp_settings):
    response = MagicMock()
    response.json.return_value = {"status": "degraded"}
    response.raise_for_status = MagicMock()
    client = MagicMock()
    client.get.return_value = response

    with pytest.raises(DocsDeliveryError, match="Unexpected health"):
        check_health(mcp_settings, client=client)


def test_append_pulse_section_calls_api(tmp_path, monkeypatch, mcp_settings, groww_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PULSE_MCP_API_KEY", "secret-key")

    health_resp = MagicMock()
    health_resp.json.return_value = {"status": "ok"}
    health_resp.raise_for_status = MagicMock()

    append_resp = MagicMock()
    append_resp.status_code = 200
    append_resp.json.return_value = {"status": "success", "result": {}}

    client = MagicMock()
    client.get.return_value = health_resp
    client.post.return_value = append_resp

    result = append_pulse_section(
        idempotency_key="groww:2026-W25",
        section_heading="2026-W25 — heading",
        doc_content="2026-W25 — heading\n\nBody text",
        document_id="test-doc-123",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=False,
    )

    assert result.appended is True
    assert result.document_id == "test-doc-123"
    assert result.section_link.startswith("https://docs.google.com/document/d/test-doc-123/edit")
    client.post.assert_called_once()
    call_kwargs = client.post.call_args
    assert call_kwargs[0][0] == "https://mcp.test/append_to_doc"
    assert call_kwargs[1]["json"]["doc_id"] == "test-doc-123"
    assert call_kwargs[1]["headers"]["X-API-Key"] == "secret-key"

    stored = load_idempotency_record("groww:2026-W25")
    assert stored is not None
    assert docs_idempotency_path().is_file()


def test_docs_append_pulse_section_alias(mcp_settings, groww_config):
    client = MagicMock()
    health_resp = MagicMock()
    health_resp.json.return_value = {"status": "ok"}
    health_resp.raise_for_status = MagicMock()
    append_resp = MagicMock()
    append_resp.status_code = 200
    append_resp.json.return_value = {"status": "success", "result": {}}
    client.get.return_value = health_resp
    client.post.return_value = append_resp

    from pulse.delivery.docs import docs_append_pulse_section, docs_get_section_link

    link = docs_get_section_link("doc-1", "2026-W25 — heading")
    assert "doc-1" in link

    result = docs_append_pulse_section(
        idempotency_key="groww:2026-W25",
        section_heading="H",
        doc_content="text\n",
        document_id="doc-1",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=True,
        force=True,
    )
    assert result.appended is True


def test_append_pulse_section_idempotent_skip(tmp_path, monkeypatch, mcp_settings, groww_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))

    store_path = docs_idempotency_path()
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(
        json.dumps(
            {
                "groww:2026-W25": {
                    "idempotency_key": "groww:2026-W25",
                    "document_id": "test-doc-123",
                    "section_heading": "H",
                    "section_link": "https://docs.google.com/document/d/test-doc-123/edit",
                    "recorded_at": "2026-06-19T00:00:00+00:00",
                }
            }
        ),
        encoding="utf-8",
    )

    client = MagicMock()
    result = append_pulse_section(
        idempotency_key="groww:2026-W25",
        section_heading="H",
        doc_content="content\n",
        document_id="test-doc-123",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=True,
    )
    assert result.skipped_duplicate is True
    assert result.appended is False
    assert result.section_link == "https://docs.google.com/document/d/test-doc-123/edit#heading=H"
    client.post.assert_not_called()


def test_append_unauthorized_api_key(mcp_settings):
    append_resp = MagicMock()
    append_resp.status_code = 401
    append_resp.text = "Unauthorized"
    append_resp.json.side_effect = ValueError("not json")

    client = MagicMock()
    client.post.return_value = append_resp

    with pytest.raises(DocsDeliveryError, match="PULSE_MCP_API_KEY"):
        append_pulse_section(
            idempotency_key="groww:2026-W25",
            section_heading="H",
            doc_content="x\n",
            document_id="doc-1",
            mcp=mcp_settings,
            client=client,
            skip_health_check=True,
            force=True,
        )
