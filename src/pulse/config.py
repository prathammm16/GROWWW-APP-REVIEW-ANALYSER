"""Load and validate product configuration from YAML."""

from __future__ import annotations

import json
import os
from enum import Enum
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


class EmailMode(str, Enum):
    DRAFT = "draft"
    SEND = "send"


class GooglePlayConfig(BaseModel):
    app_id: str = Field(..., min_length=1)
    package_url: str = Field(..., min_length=1)


class IngestionConfig(BaseModel):
    lang: str = "en"
    country: str = "in"
    page_size: int = Field(200, ge=1, le=200)
    max_pages: int = Field(50, ge=1)
    request_delay_seconds: float = Field(0.5, ge=0.0)
    max_retries: int = Field(3, ge=1)
    retry_backoff_seconds: float = Field(1.0, ge=0.0)
    min_word_count: int = Field(8, ge=1)
    required_language: str = Field("en", min_length=2, max_length=8)


class AnalysisConfig(BaseModel):
    max_reviews: int = Field(5000, ge=1)
    top_themes: int = Field(5, ge=1, le=20)
    embedding_model: str = Field("BAAI/bge-small-en-v1.5", min_length=1)
    llm_provider: Literal["groq"] = "groq"
    llm_model: str = Field("llama-3.3-70b-versatile", min_length=1)
    max_tokens_per_run: int = Field(15_000, ge=1)
    max_chars_per_review: int = Field(300, ge=50)
    reviews_per_cluster: int = Field(20, ge=5, le=50)
    groq_tpm_limit: int = Field(12_000, ge=1)
    groq_rpm_limit: int = Field(30, ge=1)


class DeliveryConfig(BaseModel):
    doc_title: str = Field(..., min_length=1)
    document_id: str = ""
    email_recipients: list[str] = Field(default_factory=list)
    email_mode: EmailMode = EmailMode.DRAFT

    @field_validator("email_recipients")
    @classmethod
    def recipients_non_empty_strings(cls, values: list[str]) -> list[str]:
        cleaned = [r.strip() for r in values if r and r.strip()]
        return cleaned


class SafetyConfig(BaseModel):
    pii_scrub: bool = True
    min_quote_length: int = Field(20, ge=1)


class PulseConfig(BaseModel):
    product: Literal["groww"] = "groww"
    display_name: str = Field(..., min_length=1)
    google_play: GooglePlayConfig
    review_window_weeks: int = Field(10, ge=8, le=12)
    ingestion: IngestionConfig = Field(default_factory=IngestionConfig)
    analysis: AnalysisConfig
    delivery: DeliveryConfig
    safety: SafetyConfig = Field(default_factory=SafetyConfig)

    @model_validator(mode="after")
    def groww_play_app_id(self) -> PulseConfig:
        if self.product == "groww" and not self.google_play.app_id:
            raise ValueError("google_play.app_id is required for Groww")
        return self


def project_root() -> Path:
    """Repository root (parent of src/)."""
    return Path(__file__).resolve().parents[2]


def load_dotenv() -> None:
    """Load ``.env`` from project root (does not override existing env vars)."""
    env_path = project_root() / ".env"
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def default_config_path() -> Path:
    env_path = os.environ.get("PULSE_CONFIG_PATH")
    if env_path:
        return Path(env_path).expanduser().resolve()
    return project_root() / "config" / "groww.yaml"


def default_mcp_config_path() -> Path:
    return project_root() / "config" / "mcp.json"


def load_config(path: Path | None = None) -> PulseConfig:
    """Load and validate groww.yaml."""
    config_path = path or default_config_path()
    if not config_path.is_file():
        raise FileNotFoundError(f"Config not found: {config_path}")

    with config_path.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)

    if not isinstance(raw, dict):
        raise ValueError(f"Invalid config format in {config_path}")

    return PulseConfig.model_validate(raw)


DEFAULT_MCP_BASE_URL = "https://web-production-42048.up.railway.app"
MCP_REPOSITORY = "https://github.com/prathammm16/GROWWW-APP-MCP-SERVER"


class HostedMcpConfig(BaseModel):
    """Hosted Railway MCP server (GROWWW-APP-MCP-SERVER)."""

    base_url: str = Field(DEFAULT_MCP_BASE_URL, min_length=1)
    repository: str = MCP_REPOSITORY
    health_path: str = "/health"
    append_doc_path: str = "/append_to_doc"
    create_draft_path: str = "/create_email_draft"
    send_email_path: str = "/send_email"


def load_mcp_config(path: Path | None = None) -> dict:
    """Load MCP server configuration."""
    mcp_path = path or default_mcp_config_path()
    if not mcp_path.is_file():
        raise FileNotFoundError(f"MCP config not found: {mcp_path}")

    with mcp_path.open(encoding="utf-8") as f:
        raw = json.load(f)

    if not isinstance(raw, dict):
        raise ValueError(f"Invalid MCP config format in {mcp_path}")

    return raw


def resolve_mcp_base_url() -> str:
    """MCP base URL: ``PULSE_MCP_URL`` env, then ``config/mcp.json``, then default."""
    env_url = os.environ.get("PULSE_MCP_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    try:
        raw = load_mcp_config()
        hosted = raw.get("hostedServer")
        if isinstance(hosted, dict) and hosted.get("baseUrl"):
            return str(hosted["baseUrl"]).rstrip("/")
    except FileNotFoundError:
        pass
    return DEFAULT_MCP_BASE_URL


def load_hosted_mcp_config() -> HostedMcpConfig:
    """Load hosted MCP settings from ``config/mcp.json`` with env override."""
    base_url = resolve_mcp_base_url()
    try:
        raw = load_mcp_config()
        hosted = raw.get("hostedServer")
        if isinstance(hosted, dict):
            return HostedMcpConfig(
                base_url=base_url,
                repository=str(hosted.get("repository", MCP_REPOSITORY)),
                health_path=str(hosted.get("healthPath", "/health")),
                append_doc_path=str(hosted.get("appendDocPath", "/append_to_doc")),
                create_draft_path=str(hosted.get("createDraftPath", "/create_email_draft")),
                send_email_path=str(hosted.get("sendEmailPath", "/send_email")),
            )
    except FileNotFoundError:
        pass
    return HostedMcpConfig(base_url=base_url)


def mcp_api_key() -> str | None:
    """API key for production Railway MCP (``X-API-Key`` header)."""
    key = os.environ.get("PULSE_MCP_API_KEY", "").strip()
    return key or None


def google_doc_id(config: PulseConfig | None = None) -> str:
    """
    Google Doc ID for pulse delivery.

    Priority: ``GOOGLE_DOC_ID`` env → ``delivery.document_id`` in groww.yaml.
    """
    env_id = os.environ.get("GOOGLE_DOC_ID", "").strip()
    if env_id:
        return env_id
    if config is not None:
        yaml_id = config.delivery.document_id.strip()
        if yaml_id:
            return yaml_id
    else:
        try:
            yaml_id = load_config().delivery.document_id.strip()
            if yaml_id:
                return yaml_id
        except FileNotFoundError:
            pass
    return ""


def mail_recipients(config: PulseConfig | None = None) -> list[str]:
    """
    Email recipients for Phase 6 Gmail drafts.

    Priority: ``PULSE_EMAIL_TO`` → ``PULSE_MAIL_RECIPIENTS`` (legacy alias) → groww.yaml.
    Values are comma-separated addresses.
    """
    for env_var in ("PULSE_EMAIL_TO", "PULSE_MAIL_RECIPIENTS"):
        env_raw = os.environ.get(env_var, "").strip()
        if env_raw:
            return [r.strip() for r in env_raw.split(",") if r.strip()]
    cfg = config if config is not None else load_config()
    return [r.strip() for r in cfg.delivery.email_recipients if r.strip()]


def email_mode(config: PulseConfig | None = None) -> EmailMode:
    """
    Email delivery mode for Phase 6.

    Priority: ``PULSE_EMAIL_MODE`` env (``draft`` | ``send``) → ``delivery.email_mode`` in groww.yaml.
    """
    env_mode = os.environ.get("PULSE_EMAIL_MODE", "").strip().lower()
    if env_mode:
        return EmailMode(env_mode)
    cfg = config if config is not None else load_config()
    return cfg.delivery.email_mode
