"""Command-line entry point: ``uv run gusteau --help``."""

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Annotated

import httpx
import typer
import uvicorn

from gusteau import __version__, db
from gusteau.config import Backend, PlanStyle, Settings
from gusteau.editor import edit_text
from gusteau.evals.cli import eval_app
from gusteau.llm import LLMError, LoggedModel, usage_summary
from gusteau.llm.demo import run_demo
from gusteau.llm.factory import make_model
from gusteau.mail import MailError, make_sender, plan_message
from gusteau.offers import Chain, Offer, OfferSourceError, ica
from gusteau.offers.http import make_client
from gusteau.offers.repository import current_offers, save_offers
from gusteau.offers.service import fetch_coop, keep_and_parse, now, parse_raw
from gusteau.pantry import add_to_pantry, clear_pantry, list_pantry, remove_from_pantry
from gusteau.planner import load_plan
from gusteau.planner.agent import PlanError, default_start
from gusteau.planner.render import render_plan
from gusteau.preferences import (
    PreferencesError,
    from_yaml,
    load_preferences,
    save_preferences,
    to_yaml,
)
from gusteau.seasonal import Availability, produce_by_availability
from gusteau.web import LOOPBACK_HOSTS, create_app
from gusteau.weekly import RETRY_AFTER_SECONDS, NoOffersError, Weekly, plan_week

app = typer.Typer(
    help="Gusteau: plan a week of meals from local supermarket offers.",
    no_args_is_help=True,
)
offers_app = typer.Typer(help="Fetch and inspect weekly offers.", no_args_is_help=True)
prefs_app = typer.Typer(help="Show and edit your preferences.", no_args_is_help=True)
pantry_app = typer.Typer(help="What you already have at home.", no_args_is_help=True)
llm_app = typer.Typer(help="Language models: try one, see what calls cost.", no_args_is_help=True)
plan_app = typer.Typer(help="Plan a week of meals and show saved plans.", no_args_is_help=True)
app.add_typer(offers_app, name="offers")
app.add_typer(prefs_app, name="prefs")
app.add_typer(pantry_app, name="pantry")
app.add_typer(llm_app, name="llm")
app.add_typer(plan_app, name="plan")
app.add_typer(eval_app, name="eval")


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


@app.command()
def backup(
    target: Annotated[Path, typer.Argument(help="File to write the copy to.", dir_okay=False)],
) -> None:
    """Copy the database (preferences, pantry, offers, plans), safely even while in use."""
    settings = Settings()
    try:
        db.backup(settings.db_path, target)
    except (FileNotFoundError, sqlite3.Error) as error:
        typer.echo(f"Backup failed: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"Copied {settings.db_path} to {target}.")


@app.command()
def web(
    host: Annotated[str, typer.Option(help="Address to listen on.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Port to listen on.")] = 8000,
    allowed_host: Annotated[
        list[str] | None,
        typer.Option(
            help="Name or address the page may be opened by; repeat for more. "
            "Default: this computer's own, and --host. With --host 0.0.0.0: any."
        ),
    ] = None,
) -> None:
    """Start the web page for preferences and the pantry."""
    allowed = list(LOOPBACK_HOSTS)
    if host not in allowed:
        typer.echo(
            f"Warning: Gusteau has no login, so anyone who can reach {host}:{port} "
            "can change your preferences and pantry.",
            err=True,
        )
        allowed = ["*"] if host in ("0.0.0.0", "::") else [*allowed, host]
    if allowed_host:
        allowed = allowed_host
    shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    typer.echo(f"Gusteau is at http://{shown}:{port}/ (Ctrl+C to stop).", err=True)
    uvicorn.run(create_app(Settings(), allowed_hosts=allowed), host=host, port=port)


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


# --- prefs ---------------------------------------------------------------------------


@prefs_app.command("show")
def prefs_show() -> None:
    """Print your preferences as YAML."""
    conn = db.connect(Settings().db_path)
    try:
        typer.echo(to_yaml(load_preferences(conn)), nl=False)
    finally:
        conn.close()


@prefs_app.command("edit")
def prefs_edit() -> None:
    """Open your preferences in your editor ($EDITOR) and save them if they are valid."""
    conn = db.connect(Settings().db_path)
    try:
        original = to_yaml(load_preferences(conn))
        text = original
        while True:
            edited = edit_text(text, suffix=".yaml")
            if edited == original:
                typer.echo("No changes.")
                return
            try:
                preferences = from_yaml(edited)
            except PreferencesError as error:
                typer.echo(f"Not saved: {error}", err=True)
                if not typer.confirm("Edit again?", default=True):
                    raise typer.Exit(1) from error
                text = f"# ERROR: {error}\n{edited}"
                continue
            save_preferences(conn, preferences, now=now())
            typer.echo("Preferences saved.")
            return
    finally:
        conn.close()


# --- pantry --------------------------------------------------------------------------


@pantry_app.command("list")
def pantry_list() -> None:
    """List what is in the pantry."""
    conn = db.connect(Settings().db_path)
    try:
        items = list_pantry(conn)
    finally:
        conn.close()
    typer.echo("\n".join(items) if items else "The pantry is empty.")


@pantry_app.command("add")
def pantry_add(names: list[str]) -> None:
    """Add items, e.g. `gusteau pantry add ris "krossade tomater" olivolja`."""
    conn = db.connect(Settings().db_path)
    try:
        added = add_to_pantry(conn, names)
    finally:
        conn.close()
    typer.echo(f"Added: {', '.join(added)}" if added else "Already in the pantry.")


@pantry_app.command("remove")
def pantry_remove(names: list[str]) -> None:
    """Remove items that are used up."""
    conn = db.connect(Settings().db_path)
    try:
        missing = remove_from_pantry(conn, names)
    finally:
        conn.close()
    if missing:
        typer.echo(f"Not in the pantry: {', '.join(missing)}", err=True)


@pantry_app.command("clear")
def pantry_clear() -> None:
    """Empty the pantry."""
    conn = db.connect(Settings().db_path)
    try:
        removed = clear_pantry(conn)
    finally:
        conn.close()
    typer.echo(f"Removed {removed} items.")


# --- llm -----------------------------------------------------------------------------


@llm_app.command("demo")
def llm_demo(
    backend: Annotated[Backend | None, typer.Option(help="Default: GUSTEAU_LLM_BACKEND.")] = None,
    model: Annotated[str | None, typer.Option(help="Model name. Default: from settings.")] = None,
    month: Annotated[
        int | None, typer.Option(min=1, max=12, help="Month 1-12 (default: this month).")
    ] = None,
) -> None:
    """Ask the model for a seasonal dinner, which needs a tool call, to check the setup."""
    settings = Settings()
    conn = db.connect(settings.db_path)
    try:
        chat = LoggedModel(make_model(settings, backend, model), conn, purpose="demo")
        answer = run_demo(chat, month or date.today().month, report=typer.echo)
    except LLMError as error:
        typer.echo(f"FAILED: {error}", err=True)
        raise typer.Exit(1) from error
    finally:
        conn.close()
    typer.echo(f"\n{answer}")


@llm_app.command("usage")
def llm_usage(
    days: Annotated[int, typer.Option(min=1, help="How many days back to count.")] = 30,
) -> None:
    """Calls, tokens, time and cost per model."""
    conn = db.connect(Settings().db_path)
    try:
        summaries = usage_summary(conn, since=datetime.now(UTC) - timedelta(days=days))
    finally:
        conn.close()
    if not summaries:
        typer.echo(f"No model calls in the last {days} days.")
        return
    for s in summaries:
        cost = "price unknown" if s.cost_usd is None else f"${s.cost_usd:.4f}"
        failed = f" ({s.failed} failed)" if s.failed else ""
        cached = f", {s.cache_read_tokens:,} from cache" if s.cache_read_tokens else ""
        typer.echo(
            f"{s.backend}:{s.model}  {s.calls} calls{failed}  "
            f"{s.input_tokens + s.cache_read_tokens + s.cache_write_tokens:,} tokens in{cached}, "
            f"{s.output_tokens:,} out  {s.seconds:.1f} s  {cost}"
        )


# --- plan ----------------------------------------------------------------------------


@plan_app.command("new")
def plan_new(
    start: Annotated[
        datetime | None,
        typer.Option(
            formats=["%Y-%m-%d"],
            help="First day of the plan and the shopping day (default: the next "
            "batch-cooking day).",
        ),
    ] = None,
    backend: Annotated[Backend | None, typer.Option(help="Default: GUSTEAU_LLM_BACKEND.")] = None,
    model_name: Annotated[
        str | None, typer.Option("--model", help="Model name. Default: from settings.")
    ] = None,
    style: Annotated[
        PlanStyle | None,
        typer.Option(help="Ask for the whole week or in steps. Default: what suits the model."),
    ] = None,
) -> None:
    """Plan the coming week from the offers, then print it as Markdown.

    Progress goes to stderr, so `gusteau plan new > week.md` saves just the plan.
    """
    settings = Settings()
    conn = db.connect(settings.db_path)
    try:
        first = start.date() if start else default_start(date.today(), load_preferences(conn))
        plan_id, saved = plan_week(
            conn,
            lambda: make_model(settings, backend, model_name),
            first,
            report=lambda line: typer.echo(line, err=True),
            style=style or settings.plan_style,
        )
    except NoOffersError as error:
        typer.echo(f"{str(error)[0].upper()}{str(error)[1:]}", err=True)
        raise typer.Exit(1) from error
    except (LLMError, PlanError) as error:
        typer.echo(f"FAILED: {error}", err=True)
        raise typer.Exit(1) from error
    finally:
        conn.close()
    typer.echo(render_plan(saved))
    typer.echo(
        f"Saved as plan {plan_id}. Show it again with `gusteau plan show {plan_id}`.", err=True
    )


@plan_app.command("show")
def plan_show(
    plan_id: Annotated[
        int | None, typer.Argument(help="Plan number (default: the latest).")
    ] = None,
) -> None:
    """Print a saved plan as Markdown."""
    conn = db.connect(Settings().db_path)
    try:
        found = load_plan(conn, plan_id)
    finally:
        conn.close()
    if found is None:
        typer.echo("No such plan." if plan_id else "No plans yet: `gusteau plan new`.", err=True)
        raise typer.Exit(1)
    typer.echo(render_plan(found[1]))


@plan_app.command("email")
def plan_email(
    plan_id: Annotated[
        int | None, typer.Argument(help="Plan number (default: the latest).")
    ] = None,
    to: Annotated[
        str | None, typer.Option(help="Send to this address instead of GUSTEAU_MAIL_TO.")
    ] = None,
    save: Annotated[
        Path | None,
        typer.Option(
            help="Write the mail to this .eml file instead of sending it.", dir_okay=False
        ),
    ] = None,
) -> None:
    """Email a saved plan (HTML, with a plain-text copy)."""
    settings = Settings()
    conn = db.connect(settings.db_path)
    try:
        found = load_plan(conn, plan_id)
    finally:
        conn.close()
    if found is None:
        typer.echo("No such plan." if plan_id else "No plans yet: `gusteau plan new`.", err=True)
        raise typer.Exit(1)
    recipient = to or settings.mail_to
    sender = settings.mail_from or settings.smtp_user
    if save is None and not recipient:
        typer.echo("No recipient: set GUSTEAU_MAIL_TO in .env or pass --to.", err=True)
        raise typer.Exit(1)
    message = plan_message(found[1], sender=sender or "gusteau@localhost", to=recipient)
    if save is not None:
        save.write_bytes(bytes(message))
        typer.echo(f"Saved plan {found[0]} as {save}; open it in a mail program to check it.")
        return
    try:
        make_sender(settings).send(message)
    except MailError as error:
        typer.echo(f"Not sent: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(f"Sent plan {found[0]} to {recipient}.")


@app.command("weekly")
def weekly(
    force: Annotated[
        bool, typer.Option(help="Plan again even if the week already has a plan.")
    ] = False,
    retry_after: Annotated[
        int, typer.Option(help="Seconds to wait before the second attempt.", min=0)
    ] = RETRY_AFTER_SECONDS,
) -> None:
    """The weekly run: fetch Coop's offers, plan the week and mail it.

    Meant for the scheduler (cron or a systemd timer) on the cooking day's morning. The
    week starts today if today is a batch-cooking day, else on the next one. A failed
    attempt is tried once more after --retry-after seconds; if that fails too, the error
    is mailed instead.
    """
    settings = Settings()
    try:
        sender = make_sender(settings)
        if not settings.mail_to:
            raise MailError("no recipient: set GUSTEAU_MAIL_TO in .env.")
    except MailError as error:  # nowhere to send the plan or the error: stop now
        typer.echo(f"Not run: {error}", err=True)
        raise typer.Exit(1) from error
    conn = db.connect(settings.db_path)
    try:
        run = Weekly(
            settings,
            conn,
            make_model=lambda: make_model(settings),
            sender=sender,
            today=date.today(),
            report=lambda line: typer.echo(line, err=True),
            force=force,
        )
        plan_id = run.run(retry_after=retry_after)
    finally:
        conn.close()
    if plan_id is None:
        raise typer.Exit(1)
