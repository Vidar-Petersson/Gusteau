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

    ica_store_id: str | None = None
    """ICA store id, e.g. "ica-supermarket-exempelby-1234567": the last part of the
    store's offers page address, https://www.ica.se/erbjudanden/{store id}/."""

    coop_ledger: str | None = None
    """Coop store ledger number: the number in the store's flyer link dr.coop.se/butik/{ledger}."""

    @cached_property
    def db_path(self) -> Path:
        return self.data_dir / "gusteau.db"

    @cached_property
    def raw_dir(self) -> Path:
        """Raw downloads from the stores, kept for debugging parsers."""
        return self.data_dir / "raw"
