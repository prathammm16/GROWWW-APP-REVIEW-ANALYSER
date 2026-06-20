"""Phase 0 tests — config and paths."""

from pathlib import Path

import pytest

from pulse.config import PulseConfig, load_config, load_mcp_config, project_root
from pulse.paths import (
    actual_reviews_path,
    analysis_dir,
    clusters_dir,
    embeddings_dir,
    ensure_data_dirs,
    ledger_dir,
    normalized_reviews_path,
    raw_dir,
    reports_dir,
)


def test_load_groww_config():
    cfg = load_config()
    assert isinstance(cfg, PulseConfig)
    assert cfg.product == "groww"
    assert cfg.google_play.app_id == "com.nextbillion.groww"
    assert 8 <= cfg.review_window_weeks <= 12
    assert cfg.delivery.email_mode.value == "draft"


def test_load_mcp_config():
    mcp = load_mcp_config()
    assert "hostedServer" in mcp
    assert mcp["hostedServer"]["baseUrl"].startswith("https://")
    assert "append_to_doc" in mcp["hostedServer"]["appendDocPath"]
    assert "create_email_draft" in mcp["hostedServer"]["createDraftPath"]
    assert "send_email" in mcp["hostedServer"]["sendEmailPath"]


def test_google_doc_id_env_over_yaml(monkeypatch):
    from pulse.config import google_doc_id, load_config

    cfg = load_config()
    cfg = cfg.model_copy(
        update={"delivery": cfg.delivery.model_copy(update={"document_id": "yaml-id"})}
    )
    assert google_doc_id(cfg) == "yaml-id"
    monkeypatch.setenv("GOOGLE_DOC_ID", "env-id")
    assert google_doc_id(cfg) == "env-id"


def test_load_hosted_mcp_config():
    from pulse.config import load_hosted_mcp_config

    hosted = load_hosted_mcp_config()
    assert hosted.base_url.startswith("https://")
    assert hosted.health_path == "/health"
    assert hosted.create_draft_path == "/create_email_draft"
    assert hosted.send_email_path == "/send_email"


def test_mail_recipients_env_over_yaml(monkeypatch):
    from pulse.config import load_config, mail_recipients

    cfg = load_config()
    monkeypatch.delenv("PULSE_EMAIL_TO", raising=False)
    monkeypatch.delenv("PULSE_MAIL_RECIPIENTS", raising=False)
    yaml_list = mail_recipients(cfg)
    assert len(yaml_list) >= 1

    monkeypatch.setenv("PULSE_MAIL_RECIPIENTS", "legacy@example.com")
    assert mail_recipients(cfg) == ["legacy@example.com"]

    monkeypatch.setenv("PULSE_EMAIL_TO", "env@example.com, other@example.com")
    assert mail_recipients(cfg) == ["env@example.com", "other@example.com"]


def test_email_mode_env_over_yaml(monkeypatch):
    from pulse.config import email_mode, load_config

    cfg = load_config()
    monkeypatch.delenv("PULSE_EMAIL_MODE", raising=False)
    assert email_mode(cfg).value == "draft"

    monkeypatch.setenv("PULSE_EMAIL_MODE", "send")
    assert email_mode(cfg).value == "send"


def test_default_config_path_exists():
    path = project_root() / "config" / "groww.yaml"
    assert path.is_file()


def test_ensure_data_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("PULSE_DATA_DIR", str(tmp_path))
    root = ensure_data_dirs()
    assert root == tmp_path
    assert raw_dir().is_dir()
    assert embeddings_dir("2026-W24").parent.is_dir()
    assert clusters_dir("2026-W24").parent.is_dir()
    assert analysis_dir("2026-W24").parent.is_dir()
    assert reports_dir().is_dir()
    assert ledger_dir().is_dir()
    from pulse.paths import delivery_dir

    assert delivery_dir().is_dir()
    assert actual_reviews_path().parent == raw_dir()
    assert normalized_reviews_path().parent == raw_dir()


def test_review_window_out_of_range(tmp_path):
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text(
        """
product: groww
display_name: Groww
google_play:
  app_id: com.nextbillion.groww
  package_url: https://play.google.com/store/apps/details?id=com.nextbillion.groww
review_window_weeks: 20
analysis:
  max_reviews: 100
  top_themes: 3
  embedding_model: BAAI/bge-small-en-v1.5
  llm_provider: groq
  llm_model: llama-3.3-70b-versatile
  max_tokens_per_run: 1000
delivery:
  doc_title: Test
  email_recipients: []
  email_mode: draft
""",
        encoding="utf-8",
    )
    with pytest.raises(Exception):
        load_config(Path(bad_yaml))
