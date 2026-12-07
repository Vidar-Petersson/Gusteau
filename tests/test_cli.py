from pathlib import Path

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
