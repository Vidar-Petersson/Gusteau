from pathlib import Path

import pytest

from gusteau.config import Settings


def test_defaults(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)  # make sure no stray .env is picked up
    settings = Settings()
    assert settings.data_dir == Path("data")
    assert settings.db_path == Path("data/gusteau.db")


def test_env_override(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path))
    assert Settings().db_path == tmp_path / "gusteau.db"
