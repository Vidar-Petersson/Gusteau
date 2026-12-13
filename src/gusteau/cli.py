"""Command-line entry point: ``uv run gusteau --help``."""

from datetime import date
from pathlib import Path
from typing import Annotated

import httpx
import typer

from gusteau import __version__, db
from gusteau.config import Settings
from gusteau.offers import Chain, Offer, OfferSourceError, ica
from gusteau.offers.http import make_client
from gusteau.offers.repository import current_offers, save_offers
from gusteau.offers.service import fetch_coop, keep_and_parse, now, parse_raw
from gusteau.seasonal import Availability, produce_by_availability

app = typer.Typer(
    help="Gusteau: plan a week of meals from local supermarket offers.",
    no_args_is_help=True,
)
offers_app = typer.Typer(help="Fetch and inspect weekly offers.", no_args_is_help=True)
app.add_typer(offers_app, name="offers")


@app.command()
def version() -> None:
    """Print the installed version."""
    typer.echo(__version__)


@app.command()
def season(
    month: Annotated[
        int | None, typer.Option(min=1, max=12, help="Month 1-12 (default: this month).")
    ] = None,
) -> None:
    """List Swedish produce in season (and from storage) this month."""
    groups = produce_by_availability(month or date.today().month)
    for kind, label in [(Availability.SEASON, "In season"), (Availability.STORED, "Stored")]:
        names = ", ".join(item.name for item in groups[kind])
        typer.echo(f"{label}: {names or '-'}")


@app.command()
def config() -> None:
    """Show the effective settings (useful for checking your .env)."""
    settings = Settings()
    for name, value in settings.model_dump().items():
        typer.echo(f"{name} = {value}")
    typer.echo(f"db_path = {settings.db_path}")


# --- offers ----------------------------------------------------------------------------


def _store_id(settings: Settings, chain: Chain) -> str | None:
    return settings.ica_store_id if chain is Chain.ICA else settings.coop_ledger


def _report_saved(chain: Chain, store_id: str, offers: list[Offer]) -> None:
    member = sum(offer.member_only for offer in offers)
    typer.echo(f"{chain.value} {store_id}: {len(offers)} offers saved ({member} member prices)")


def _print_offers(offers: list[Offer]) -> None:
    for offer in offers:
        member = " [member]" if offer.member_only else ""
        brand = f" ({offer.brand})" if offer.brand else ""
        typer.echo(
            f"{offer.chain.value:<4}  {offer.deal.text:<22}  {offer.name}{brand}{member}"
            f"  until {offer.valid_to}"
        )


@offers_app.command("fetch")
def offers_fetch() -> None:
    """Download this week's Coop offers and save them. (ICA: see `offers import`.)"""
    settings = Settings()
    if settings.ica_store_id:
        typer.echo(
            "ica: ica.se blocks scripts, so ICA offers are imported from your browser.\n"
            f"     Open {ica.offers_url(settings.ica_store_id)}, save the page (Ctrl+S) and run\n"
            "     `gusteau offers import ica <saved file>`."
        )
    if not settings.coop_ledger:
        typer.echo("coop: no store configured. Set GUSTEAU_COOP_LEDGER to fetch Coop offers.")
        raise typer.Exit(0 if settings.ica_store_id else 1)

    conn = db.connect(settings.db_path)
    try:
        with make_client() as client:
            offers = fetch_coop(client, settings.coop_ledger, settings.raw_dir)
        save_offers(conn, Chain.COOP, settings.coop_ledger, offers, fetched_at=now())
    except (OfferSourceError, httpx.HTTPError) as error:
        typer.echo(f"coop {settings.coop_ledger}: FAILED: {error}", err=True)
        typer.echo(f"Raw downloads are kept in {settings.raw_dir} for debugging.", err=True)
        raise typer.Exit(1) from error
    finally:
        conn.close()
    _report_saved(Chain.COOP, settings.coop_ledger, offers)


@offers_app.command("import")
def offers_import(
    chain: Chain,
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
) -> None:
    """Save offers from a file: an ICA offers page saved from your browser (or a Coop answer)."""
    settings = Settings()
    store_id = _store_id(settings, chain)
    if not store_id:
        variable = "GUSTEAU_ICA_STORE_ID" if chain is Chain.ICA else "GUSTEAU_COOP_LEDGER"
        typer.echo(f"No {chain.value} store configured. Set {variable} first.", err=True)
        raise typer.Exit(1)
    try:
        offers = keep_and_parse(settings.raw_dir, chain, store_id, path.read_text(encoding="utf-8"))
    except OfferSourceError as error:
        typer.echo(f"FAILED: {error}", err=True)
        raise typer.Exit(1) from error
    conn = db.connect(settings.db_path)
    try:
        save_offers(conn, chain, store_id, offers, fetched_at=now())
    finally:
        conn.close()
    _report_saved(chain, store_id, offers)


@offers_app.command("show")
def offers_show(
    chain: Annotated[Chain | None, typer.Option(help="Only show one chain.")] = None,
) -> None:
    """List the saved offers that are valid today."""
    settings = Settings()
    conn = db.connect(settings.db_path)
    offers = current_offers(conn, on=date.today(), chain=chain)
    conn.close()
    if not offers:
        typer.echo(
            "No current offers saved. Run `gusteau offers fetch` or `gusteau offers import` first."
        )
        return
    _print_offers(offers)


@offers_app.command("parse")
def offers_parse(
    chain: Chain,
    path: Annotated[Path, typer.Argument(exists=True, dir_okay=False, readable=True)],
    store_id: Annotated[str, typer.Option(help="Store id to record on the offers.")] = "local",
) -> None:
    """Parse a saved download without using the network (for debugging a parser)."""
    try:
        offers = parse_raw(chain, path.read_text(encoding="utf-8"), store_id)
    except OfferSourceError as error:
        typer.echo(f"FAILED: {error}", err=True)
        raise typer.Exit(1) from error
    _print_offers(offers)
    typer.echo(f"\n{len(offers)} offers parsed.")
