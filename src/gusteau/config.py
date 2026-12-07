"""Application settings.

Settings are read from environment variables prefixed with ``GUSTEAU_`` and from an
optional ``.env`` file in the working directory. Secrets (API keys, SMTP passwords)
belong in ``.env``, which is git-ignored, never in code or in the repository.

Personal preferences (stores, diet, pantry) are *not* settings: they are user data
that the web page edits, so they will live in the database instead.
"""

from functools import cached_property
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="GUSTEAU_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    data_dir: Path = Path("data")
    """Directory for the SQLite database and cached downloads. Never committed."""

    @cached_property
    def db_path(self) -> Path:
        return self.data_dir / "gusteau.db"
