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
from gusteau.offers.service import fetch_store, now, parse_raw

app = typer.Typer(
    help="Gusteau: plan a week of meals from local supermarket offers.",
    no_args_is_help=True,
)
offers_app = typer.Typer(help="Fetch and inspect weekly offers.", no_args_is_help=True)
stores_app = typer.Typer(help="Look up store ids.", no_args_is_help=True)
app.add_typer(offers_app, name="offers")
app.add_typer(stores_app, name="stores")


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


# --- offers ----------------------------------------------------------------------------


def _configured_stores(settings: Settings) -> list[tuple[Chain, str]]:
    stores: list[tuple[Chain, str]] = []
    if settings.ica_store_id:
        stores.append((Chain.ICA, settings.ica_store_id))
    if settings.coop_ledger:
        stores.append((Chain.COOP, settings.coop_ledger))
    return stores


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
    """Download this week's offers from every configured store and save them."""
    settings = Settings()
    stores = _configured_stores(settings)
    if not stores:
        typer.echo("No stores configured. Set GUSTEAU_ICA_STORE_ID and/or GUSTEAU_COOP_LEDGER.")
        raise typer.Exit(1)

    failed = False
    conn = db.connect(settings.db_path)
    with make_client() as client:
        for chain, store_id in stores:
            try:
                offers = fetch_store(client, chain, store_id, settings.raw_dir)
            except (OfferSourceError, httpx.HTTPError) as error:
                typer.echo(f"{chain.value} {store_id}: FAILED: {error}", err=True)
                failed = True
                continue
            save_offers(conn, chain, store_id, offers, fetched_at=now())
            member = sum(offer.member_only for offer in offers)
            typer.echo(f"{chain.value} {store_id}: {len(offers)} offers ({member} member prices)")
    conn.close()
    if failed:
        typer.echo(f"Raw downloads are kept in {settings.raw_dir} for debugging.", err=True)
        raise typer.Exit(1)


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
        typer.echo("No current offers saved. Run `gusteau offers fetch` first.")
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


# --- stores ----------------------------------------------------------------------------


_STORE_QUERY_HELP = 'Words from the store name or town, e.g. "maxi angsby".'


@stores_app.command("ica")
def stores_ica(query: Annotated[str, typer.Argument(help=_STORE_QUERY_HELP)]) -> None:
    """Search ICA's store list for a store id to put in GUSTEAU_ICA_STORE_ID."""
    with make_client() as client:
        matches = ica.search_stores(client, query)
    if not matches:
        typer.echo("No matching stores. ICA writes town names without å, ä and ö.")
        return
    for match in matches:
        typer.echo(f"{match.store_id}  ({match.town})")
