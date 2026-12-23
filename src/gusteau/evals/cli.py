"""``gusteau eval``: run the evals and compare models."""

from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer

from gusteau import db
from gusteau.config import Backend, Settings
from gusteau.evals.cases import Case, CaseError, load_cases, pick_cases
from gusteau.evals.measures import unknown_ingredients
from gusteau.evals.report import make_report
from gusteau.evals.results import Run, read_lines
from gusteau.evals.runner import is_current, run_cases
from gusteau.llm import ChatModel, LoggedModel
from gusteau.llm.factory import make_model
from gusteau.planner.foods import load_foods

eval_app = typer.Typer(
    help="Compare language models on made-up example weeks.", no_args_is_help=True
)

CaseNames = Annotated[
    list[str] | None, typer.Option("--case", help="Only this example week (repeatable).")
]
MaxUsd = Annotated[
    float, typer.Option(min=0, help="Stop before the next call once this much is spent.")
]


def _runs_file(settings: Settings) -> Path:
    return settings.data_dir / "evals" / "runs.jsonl"


def _label(settings: Settings, model: ChatModel) -> str:
    """The model as results name it. Claude's effort changes the plans, so it is included."""
    effort = settings.claude_effort if model.backend == Backend.CLAUDE else None
    return f"{model.backend}:{model.model}" + (f" ({effort} effort)" if effort else "")


def _cases(names: list[str] | None) -> list[Case]:
    try:
        return pick_cases(names or [])
    except CaseError as error:
        typer.echo(str(error)[0].upper() + str(error)[1:], err=True)
        raise typer.Exit(1) from error


def _current_runs(settings: Settings, cases: list[Case]) -> list[Run]:
    """The saved runs of ``cases`` made with today's prompt. Says how many are older."""
    names = {case.name: case for case in cases}
    runs = [run for run in read_lines(_runs_file(settings), Run) if run.case in names]
    kept = [run for run in runs if is_current(run, names[run.case])]
    if old := len(runs) - len(kept):
        typer.echo(
            f"Left out {old} runs made with an older prompt, week or output limit.", err=True
        )
    if not kept:
        typer.echo("No results yet: `gusteau eval run`.", err=True)
        raise typer.Exit(1)
    return kept


@eval_app.command("cases")
def eval_cases() -> None:
    """List the example weeks."""
    for case in load_cases().values():
        typer.echo(f"{case.name} ({len(case.context().catalogue)} offers)\n  {case.about}")


@eval_app.command("run")
def eval_run(
    backend: Annotated[Backend | None, typer.Option(help="Default: GUSTEAU_LLM_BACKEND.")] = None,
    model_name: Annotated[
        str | None, typer.Option("--model", help="Model name. Default: from settings.")
    ] = None,
    repeats: Annotated[int, typer.Option(min=1, help="Plans per example week.")] = 3,
    case: CaseNames = None,
    max_usd: MaxUsd = 5,
) -> None:
    """Plan every example week with one model and save the plans (this costs money).

    Run it again after an interruption, or with more repeats, and it makes only the
    plans that are missing.
    """
    settings = Settings()
    cases = _cases(case)
    model = make_model(settings, backend, model_name)
    conn = db.connect(settings.db_path)
    try:
        complete = run_cases(
            LoggedModel(model, conn, purpose="eval"),
            _label(settings, model),
            cases,
            repeats,
            _runs_file(settings),
            Decimal(str(max_usd)),
            typer.echo,
        )
    finally:
        conn.close()
    if not complete:
        raise typer.Exit(1)


@eval_app.command("report")
def eval_report(
    case: CaseNames = None,
    unknown: Annotated[
        bool, typer.Option("--unknown", help="List ingredients the food table is missing.")
    ] = False,
) -> None:
    """Compare the models that have been run, as Markdown tables."""
    settings = Settings()
    runs = _current_runs(settings, _cases(case))
    cases, foods = load_cases(), load_foods()
    if unknown:
        missing = Counter(
            name
            for run in runs
            if run.plan is not None
            for name in unknown_ingredients(run.plan, cases[run.case].context(), foods)
        )
        for name, count in missing.most_common():
            typer.echo(f"{count:>4}  {name}")
        return
    typer.echo(make_report(runs, cases, foods))
