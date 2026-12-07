"""Command-line entry point: ``uv run gusteau --help``."""

import typer

from gusteau import __version__
from gusteau.config import Settings

app = typer.Typer(
    help="Gusteau: plan a week of meals from local supermarket offers.",
    no_args_is_help=True,
)


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def config() -> None:
    """Show the effective settings (useful for checking your .env)."""
    settings = Settings()
    for name, value in settings.model_dump().items():
        typer.echo(f"{name} = {value}")
    typer.echo(f"db_path = {settings.db_path}")
