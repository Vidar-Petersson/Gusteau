"""Application settings.

Settings are read from environment variables prefixed with ``GUSTEAU_`` and from an
optional ``.env`` file in the working directory. Secrets (API keys, SMTP passwords)
belong in ``.env``, which is git-ignored, never in code or in the repository.

Personal preferences (stores, diet, pantry) are *not* settings: they are user data
that the web page edits, so they will live in the database instead.
"""

from enum import StrEnum
from functools import cached_property
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from gusteau.llm.claude import DEFAULT_MODEL as DEFAULT_CLAUDE_MODEL
from gusteau.llm.claude import Effort
from gusteau.llm.ollama import DEFAULT_CONTEXT_TOKENS, DEFAULT_HOST
from gusteau.llm.ollama import DEFAULT_MODEL as DEFAULT_OLLAMA_MODEL


class Backend(StrEnum):
    """Where the language model runs."""

    CLAUDE = "claude"
    OLLAMA = "ollama"


class PlanStyle(StrEnum):
    """How the model is asked for a week."""

    WHOLE = "whole"
    """Everything in one answer."""
    STEPS = "steps"
    """First the dishes, then what is eaten when, then one recipe at a time."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GUSTEAU_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Path("data")
    """Directory for the SQLite database and cached downloads. Never committed."""

    ica_store_id: str | None = None
    """ICA store id, e.g. "ica-supermarket-exempelby-1234567": the last part of the
    store's offers page address, https://www.ica.se/erbjudanden/{store id}/."""

    coop_ledger: str | None = None
    """Coop store ledger number: the number in the store's flyer link dr.coop.se/butik/{ledger}."""

    llm_backend: Backend = Backend.CLAUDE
    """Which language model to use."""

    claude_model: str = DEFAULT_CLAUDE_MODEL
    """Claude model id, e.g. claude-haiku-5-5, claude-sonnet-5-6 or claude-opus-5-6."""

    claude_effort: Effort | None = None
    """How hard Claude thinks: low, medium, high, xhigh or max. Unset: the model's default."""

    anthropic_api_key: SecretStr | None = Field(default=None, validation_alias="ANTHROPIC_API_KEY")
    """Claude API key, read from ANTHROPIC_API_KEY (no GUSTEAU_ prefix, as in Anthropic's
    own tools)."""

    ollama_model: str = DEFAULT_OLLAMA_MODEL
    """A model you have pulled with `ollama pull`, e.g. qwen3.5:4b or qwen3.5:9b."""

    ollama_host: str = DEFAULT_HOST
    """Where Ollama listens. Another computer on your network works too."""

    ollama_context_tokens: int = DEFAULT_CONTEXT_TOKENS
    """How much text the local model can see at once. More needs more memory."""

    plan_style: PlanStyle | None = None
    """whole or steps. Unset: whole with Claude, steps with a local model."""

    smtp_host: str = "smtp.gmail.com"
    """Mail server for sending the weekly plan. Gmail's works with an app password."""

    smtp_port: int = 465
    """465 is SMTP over TLS from the first byte, which Gmail offers."""

    smtp_user: str | None = None
    """The account that sends, e.g. a Gmail address made just for Gusteau."""

    smtp_password: SecretStr | None = None
    """For Gmail, an app password (it needs two-step verification on the account)."""

    mail_to: str | None = None
    """Where the weekly plan goes."""

    mail_from: str | None = None
    """The sender shown in the mail. Unset: smtp_user."""

    @cached_property
    def db_path(self) -> Path:
        return self.data_dir / "gusteau.db"

    @cached_property
    def raw_dir(self) -> Path:
        """Raw downloads from the stores, kept for debugging parsers."""
        return self.data_dir / "raw"
