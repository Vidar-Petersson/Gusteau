from pathlib import Path

import pytest
from typer.testing import CliRunner

from gusteau import __version__
from gusteau.cli import app

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == __version__


def test_config_lists_db_path() -> None:
    result = runner.invoke(app, ["config"])
    assert result.exit_code == 0
    assert "db_path" in result.stdout


def test_offers_parse_saved_file() -> None:
    fixture = Path(__file__).parent / "fixtures" / "ica_offers_page.html"
    result = runner.invoke(app, ["offers", "parse", "ica", str(fixture)])
    assert result.exit_code == 0, result.output
    assert "Kycklingfilé" in result.stdout
    assert "4 offers parsed." in result.stdout


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def ica_only(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("GUSTEAU_ICA_STORE_ID", "ica-exempel-123")
    monkeypatch.delenv("GUSTEAU_COOP_LEDGER", raising=False)
    return tmp_path


def test_import_saved_ica_page(ica_only: Path) -> None:
    result = runner.invoke(app, ["offers", "import", "ica", str(FIXTURES / "ica_offers_page.html")])
    assert result.exit_code == 0, result.output
    assert "offers saved" in result.stdout
    assert (ica_only / "data" / "raw" / "ica-ica-exempel-123.html").exists()


def test_import_without_store_configured(ica_only: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GUSTEAU_ICA_STORE_ID")
    result = runner.invoke(app, ["offers", "import", "ica", str(FIXTURES / "ica_offers_page.html")])
    assert result.exit_code == 1
    assert "GUSTEAU_ICA_STORE_ID" in result.output


def test_fetch_explains_how_to_import_ica(ica_only: Path) -> None:
    result = runner.invoke(app, ["offers", "fetch"])
    assert result.exit_code == 0, result.output
    assert "https://www.ica.se/erbjudanden/ica-exempel-123/" in result.stdout
    assert "gusteau offers import ica" in result.stdout


def test_season_lists_produce_for_a_month() -> None:
    result = runner.invoke(app, ["season", "--month", "7"])
    assert result.exit_code == 0, result.output
    assert "In season:" in result.stdout
    assert "Jordgubbar" in result.stdout
