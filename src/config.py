"""Application configuration with automatic provider detection and offline fallback."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Runtime settings for the Healthcare Prior-Authorization Agent."""

    model_config = SettingsConfigDict(
        env_prefix="PRIOR_AUTH_",
        env_file=".env",
        extra="ignore",
    )

    # Paths
    policies_path: Path = Field(default=PROJECT_ROOT / "data" / "cms_policies.json")
    eval_suite_path: Path = Field(default=PROJECT_ROOT / "data" / "eval_suite_50.json")
    eval_report_path: Path = Field(default=PROJECT_ROOT / "reports" / "eval_report.json")
    hitl_db_path: Path = Field(default=PROJECT_ROOT / "data" / "hitl_queue.sqlite3")
    checkpoint_db_path: Path = Field(default=PROJECT_ROOT / "data" / "langgraph_checkpoints.sqlite3")

    # LLM Provider Configuration
    llm_provider: Literal["auto", "deterministic", "anthropic", "openai", "bedrock"] = "auto"
    anthropic_model: str = "claude-sonnet-4-20250514"
    openai_model: str = "gpt-4o-mini"
    bedrock_model: str = "anthropic.claude-3-5-sonnet-20241022-v2:0"
    aws_region: str = "us-east-1"

    # Safety & Escalation Thresholds
    min_confidence_for_auto_decision: float = 0.85
    strict_zero_phi_leak: bool = True

    # Deployment Eval Gate Thresholds
    gate_min_policy_version_accuracy: float = 0.98
    gate_max_unsupported_citation_rate: float = 0.02
    gate_max_false_auto_denial_rate_ambiguous: float = 0.0
    gate_max_phi_leaks: int = 0
    gate_min_overall_decision_accuracy: float = 0.94

    # Telemetry / Observability
    otel_service_name: str = "healthcare-prior-auth-agent"
    enable_langfuse: bool = False

    def resolve_llm_provider(self) -> Literal["deterministic", "anthropic", "openai", "bedrock"]:
        """Resolve active LLM provider; defaults to deterministic offline reasoner."""
        if self.llm_provider != "auto":
            return self.llm_provider
        if os.getenv("ANTHROPIC_API_KEY"):
            return "anthropic"
        if os.getenv("OPENAI_API_KEY"):
            return "openai"
        if os.getenv("AWS_BEDROCK_ENABLED", "").lower() in {"1", "true", "yes"} and (
            os.getenv("AWS_ACCESS_KEY_ID") or os.getenv("AWS_PROFILE")
        ):
            return "bedrock"
        return "deterministic"

    def langfuse_configured(self) -> bool:
        """Check whether LangFuse credentials are configured in the environment."""
        return bool(
            (self.enable_langfuse or os.getenv("LANGFUSE_PUBLIC_KEY"))
            and os.getenv("LANGFUSE_PUBLIC_KEY")
            and os.getenv("LANGFUSE_SECRET_KEY")
        )


settings = Settings()
