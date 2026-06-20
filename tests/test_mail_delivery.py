"""Phase 6 tests — Gmail delivery client."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from pulse.config import EmailMode, HostedMcpConfig, PulseConfig, load_config
from pulse.delivery.mail import (
    MailDeliveryError,
    create_pulse_draft,
    gmail_get_message,
    gmail_send_message,
    inject_section_link,
    load_mail_idempotency_record,
    resolve_section_link,
)
from pulse.models import ReportEmail
from pulse.paths import mail_idempotency_path
from pulse.rendering.email import SECTION_LINK_PLACEHOLDER


@pytest.fixture
def mcp_settings() -> HostedMcpConfig:
    return HostedMcpConfig(base_url="https://mcp.test")


@pytest.fixture
def groww_config() -> PulseConfig:
    cfg = load_config()
    return cfg.model_copy(
        update={
            "delivery": cfg.delivery.model_copy(
                update={
                    "email_recipients": ["alice@example.com", "bob@example.com"],
                    "email_mode": EmailMode.DRAFT,
                }
            )
        }
    )


def _sample_email() -> ReportEmail:
    return ReportEmail(
        subject="Groww Weekly Review Pulse — 2026-W25",
        text_body=f"Teaser line\n\nRead full report: {SECTION_LINK_PLACEHOLDER}",
        html_body=f'<a href="{SECTION_LINK_PLACEHOLDER}">Read full report</a>',
        recipients=["alice@example.com"],
    )


def test_inject_section_link():
    email = _sample_email()
    filled = inject_section_link(email, "https://docs.example.com/edit")
    assert SECTION_LINK_PLACEHOLDER not in filled.text_body
    assert "https://docs.example.com/edit" in filled.text_body
    assert "https://docs.example.com/edit" in filled.html_body


def test_resolve_section_link_explicit():
    link = resolve_section_link("groww:2026-W25", section_link="https://explicit.link")
    assert link == "https://explicit.link"


def test_resolve_section_link_missing():
    with pytest.raises(MailDeliveryError, match="section_link"):
        resolve_section_link("groww:missing")


def test_resolve_section_link_prefers_configured_doc_id(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("GOOGLE_DOC_ID", "real-doc-id-from-env")

    from pulse.paths import docs_idempotency_path

    store_path = docs_idempotency_path()
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(
        json.dumps(
            {
                "groww:2026-W25": {
                    "idempotency_key": "groww:2026-W25",
                    "document_id": "doc-1",
                    "section_heading": "H",
                    "section_link": "https://docs.google.com/document/d/doc-1/edit#heading=H",
                    "recorded_at": "2026-06-19T00:00:00+00:00",
                }
            }
        ),
        encoding="utf-8",
    )

    link = resolve_section_link(
        "groww:2026-W25",
        section_heading="2026-W25 — 15 Jun to 21 Jun 2026",
    )
    assert "real-doc-id-from-env" in link
    assert "doc-1" not in link
    assert "2026-W25" in link


def test_gmail_send_message_endpoint_missing(mcp_settings):
    send_resp = MagicMock()
    send_resp.status_code = 404
    send_resp.text = '{"detail":"Not Found"}'
    send_resp.json.return_value = {"detail": "Not Found"}

    client = MagicMock()
    client.post.return_value = send_resp

    with pytest.raises(MailDeliveryError, match="send_email is not available"):
        gmail_send_message(
            idempotency_key="k",
            to="a@example.com",
            subject="s",
            text_body="b",
            mcp=mcp_settings,
            client=client,
        )


def test_send_mode_calls_send_endpoint(tmp_path, monkeypatch, mcp_settings, groww_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PULSE_MCP_API_KEY", "secret")
    monkeypatch.setenv("PULSE_EMAIL_MODE", "send")
    monkeypatch.delenv("PULSE_EMAIL_TO", raising=False)

    send_resp = MagicMock()
    send_resp.status_code = 200
    send_resp.json.return_value = {
        "status": "success",
        "result": {"messageId": "msg-sent-1"},
    }
    client = MagicMock()
    client.post.return_value = send_resp

    from pulse.delivery.mail import deliver_pulse_mail

    result = deliver_pulse_mail(
        idempotency_key="groww:2026-W25",
        email=_sample_email(),
        section_link="https://docs.google.com/document/d/abc/edit",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=True,
        force=True,
    )
    assert result.mode == "send"
    assert result.message_ids == ["msg-sent-1", "msg-sent-1"]
    assert client.post.call_args[0][0] == "https://mcp.test/send_email"


def test_send_mode_unavailable_on_hosted_mcp(groww_config, monkeypatch):
    monkeypatch.setenv("PULSE_EMAIL_MODE", "send")
    cfg = groww_config.model_copy(
        update={"delivery": groww_config.delivery.model_copy(update={"email_mode": EmailMode.DRAFT})}
    )

    send_resp = MagicMock()
    send_resp.status_code = 404
    send_resp.text = "Not Found"
    send_resp.json.return_value = {"detail": "Not Found"}
    client = MagicMock()
    client.post.return_value = send_resp

    from pulse.delivery.mail import deliver_pulse_mail

    with pytest.raises(MailDeliveryError, match="send_email is not available"):
        deliver_pulse_mail(
            idempotency_key="groww:2026-W25",
            email=_sample_email(),
            section_link="https://doc",
            config=cfg,
            mcp=HostedMcpConfig(base_url="https://mcp.test"),
            client=client,
            skip_health_check=True,
            force=True,
        )


def test_create_pulse_draft_calls_api(tmp_path, monkeypatch, mcp_settings, groww_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PULSE_MCP_API_KEY", "secret")
    monkeypatch.delenv("PULSE_EMAIL_TO", raising=False)
    monkeypatch.delenv("PULSE_MAIL_RECIPIENTS", raising=False)

    draft_resp = MagicMock()
    draft_resp.status_code = 200
    draft_resp.json.return_value = {
        "status": "success",
        "result": {"id": "draft-1", "message": {"id": "msg-1"}},
    }

    client = MagicMock()
    client.post.return_value = draft_resp

    from pulse.delivery.mail import create_pulse_draft

    result = create_pulse_draft(
        idempotency_key="groww:2026-W25",
        email=_sample_email(),
        section_link="https://docs.google.com/document/d/abc/edit",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=True,
        force=True,
    )

    assert result.created is True
    assert result.recipients == ["alice@example.com", "bob@example.com"]
    assert result.draft_ids == ["draft-1", "draft-1"]
    assert result.message_ids == ["msg-1", "msg-1"]
    assert client.post.call_count == 2
    call_kwargs = client.post.call_args
    assert call_kwargs[0][0] == "https://mcp.test/create_email_draft"
    sent = call_kwargs[1]["json"]
    assert "https://docs.google.com/document/d/abc/edit" in sent["body"]
    assert "https://docs.google.com/document/d/abc/edit" in sent["html_body"]
    assert call_kwargs[1]["headers"]["X-API-Key"] == "secret"

    stored = load_mail_idempotency_record("groww:2026-W25")
    assert stored is not None
    assert mail_idempotency_path().is_file()


def test_create_pulse_draft_env_recipients_override(tmp_path, monkeypatch, mcp_settings, groww_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PULSE_MCP_API_KEY", "secret")
    monkeypatch.setenv("PULSE_EMAIL_TO", "env-only@example.com")

    draft_resp = MagicMock()
    draft_resp.status_code = 200
    draft_resp.json.return_value = {
        "status": "success",
        "result": {"id": "draft-env", "message": {"id": "msg-env"}},
    }
    client = MagicMock()
    client.post.return_value = draft_resp

    from pulse.delivery.mail import create_pulse_draft

    result = create_pulse_draft(
        idempotency_key="groww:2026-W25",
        email=_sample_email(),
        section_link="https://docs.google.com/document/d/abc/edit",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=True,
        force=True,
    )
    assert result.recipients == ["env-only@example.com"]
    assert client.post.call_count == 1


def test_create_pulse_draft_idempotent_skip(tmp_path, monkeypatch, mcp_settings, groww_config):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))

    store_path = mail_idempotency_path()
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(
        json.dumps(
            {
                "groww:2026-W25": {
                    "idempotency_key": "groww:2026-W25",
                    "mode": "draft",
                    "recipients": ["alice@example.com"],
                    "draft_ids": ["draft-old"],
                    "message_ids": [],
                    "section_link": "https://doc.link",
                    "recorded_at": "2026-06-19T00:00:00+00:00",
                }
            }
        ),
        encoding="utf-8",
    )

    client = MagicMock()
    from pulse.delivery.mail import create_pulse_draft

    result = create_pulse_draft(
        idempotency_key="groww:2026-W25",
        email=_sample_email(),
        section_link="https://doc.link",
        config=groww_config,
        mcp=mcp_settings,
        client=client,
        skip_health_check=True,
    )
    assert result.skipped_duplicate is True
    client.post.assert_not_called()


def test_gmail_get_message_from_store(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    store_path = mail_idempotency_path()
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(
        json.dumps(
            {
                "groww:2026-W25": {
                    "idempotency_key": "groww:2026-W25",
                    "mode": "draft",
                    "recipients": ["a@example.com"],
                    "draft_ids": ["d1"],
                    "message_ids": ["m1"],
                    "section_link": "https://doc",
                    "recorded_at": "2026-06-19T00:00:00+00:00",
                }
            }
        ),
        encoding="utf-8",
    )
    meta = gmail_get_message("groww:2026-W25")
    assert meta["draft_ids"] == ["d1"]
    assert meta["mode"] == "draft"


def test_send_mode_rejected(groww_config, monkeypatch):
    """Legacy test name — send mode now routes to send endpoint (404 when unavailable)."""
    monkeypatch.setenv("PULSE_EMAIL_MODE", "send")
    cfg = groww_config.model_copy(
        update={"delivery": groww_config.delivery.model_copy(update={"email_mode": EmailMode.DRAFT})}
    )
    from pulse.delivery.mail import deliver_pulse_mail

    send_resp = MagicMock()
    send_resp.status_code = 404
    send_resp.text = "Not Found"
    send_resp.json.return_value = {"detail": "Not Found"}
    client = MagicMock()
    client.post.return_value = send_resp

    with pytest.raises(MailDeliveryError, match="send_email is not available"):
        deliver_pulse_mail(
            idempotency_key="groww:2026-W25",
            email=_sample_email(),
            section_link="https://doc",
            config=cfg,
            mcp=HostedMcpConfig(base_url="https://mcp.test"),
            client=client,
            skip_health_check=True,
            force=True,
        )


def test_create_draft_unauthorized_api_key(mcp_settings, groww_config):
    draft_resp = MagicMock()
    draft_resp.status_code = 401
    draft_resp.text = "Unauthorized"
    draft_resp.json.side_effect = ValueError("not json")

    client = MagicMock()
    client.post.return_value = draft_resp

    with pytest.raises(MailDeliveryError, match="PULSE_MCP_API_KEY"):
        create_pulse_draft(
            idempotency_key="groww:2026-W25",
            email=_sample_email(),
            section_link="https://doc",
            config=groww_config,
            mcp=mcp_settings,
            client=client,
            skip_health_check=True,
            force=True,
        )
