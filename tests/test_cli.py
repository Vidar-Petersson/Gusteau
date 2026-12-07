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
