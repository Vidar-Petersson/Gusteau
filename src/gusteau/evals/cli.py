"""``gusteau eval``: run the evals, have the plans judged and compare models."""

from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import typer

from gusteau import db
from gusteau.config import Backend, PlanStyle, Settings
from gusteau.evals.cases import Case, CaseError, load_cases, pick_cases
from gusteau.evals.grade import Grade, plans_to_grade
from gusteau.evals.judge import (
    DEFAULT_JUDGE,
    QUESTIONS,
    SCALE,
    Question,
    Review,
    judge_runs,
    review_message,
    rubric_fingerprint,
)
from gusteau.evals.measures import unknown_ingredients
from gusteau.evals.report import make_report
from gusteau.evals.results import Run, append_line, read_lines
from gusteau.evals.runner import is_current, run_cases
from gusteau.llm import ChatModel, LoggedModel
from gusteau.llm.factory import make_model
from gusteau.planner.foods import load_foods
from gusteau.planner.styles import style_for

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


def _reviews_file(settings: Settings) -> Path:
    return settings.data_dir / "evals" / "reviews.jsonl"


def _grades_file(settings: Settings) -> Path:
    return settings.data_dir / "evals" / "grades.jsonl"


def _label(settings: Settings, model: ChatModel, style: PlanStyle = PlanStyle.WHOLE) -> str:
    """The model as results name it, with what else changes its answers."""
    notes: list[str] = []
    if model.backend == Backend.CLAUDE and settings.claude_effort:
        notes.append(f"{settings.claude_effort} effort")
    if style is PlanStyle.STEPS:
        notes.append("in steps")
    return f"{model.backend}:{model.model}" + (f" ({', '.join(notes)})" if notes else "")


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
        typer.echo(f"Left out {old} runs made with an older prompt, week or planner.", err=True)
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
    style: Annotated[
        PlanStyle | None,
        typer.Option(help="Ask for the whole week or in steps. Default: what suits the model."),
    ] = None,
    max_usd: MaxUsd = 5,
) -> None:
    """Plan every example week with one model and save the plans (this costs money).

    Run it again after an interruption, or with more repeats, and it makes only the
    plans that are missing.
    """
    settings = Settings()
    cases = _cases(case)
    model = make_model(settings, backend, model_name)
    style = style_for(model, style or settings.plan_style)
    conn = db.connect(settings.db_path)
    try:
        complete = run_cases(
            LoggedModel(model, conn, purpose="eval"),
            _label(settings, model, style),
            cases,
            repeats,
            _runs_file(settings),
            Decimal(str(max_usd)),
            typer.echo,
            style,
        )
    finally:
        conn.close()
    if not complete:
        raise typer.Exit(1)


@eval_app.command("judge")
def eval_judge(
    backend: Annotated[Backend, typer.Option(help="Where the judge runs.")] = Backend.CLAUDE,
    model_name: Annotated[str, typer.Option("--model", help="The judge.")] = DEFAULT_JUDGE,
    controls: Annotated[
        int, typer.Option(min=0, help="Plans to show again with swapped recipe steps.")
    ] = 3,
    case: CaseNames = None,
    max_usd: MaxUsd = 5,
) -> None:
    """Have a language model review the accepted plans (this costs money)."""
    settings = Settings()
    runs = _current_runs(settings, _cases(case))
    judge = make_model(settings, backend, model_name)
    label = _label(settings, judge)
    if any(run.model.split(" ")[0] == label.split(" ")[0] for run in runs):
        typer.echo(f"Note: {label} also reviews its own plans and may favour them.", err=True)
    conn = db.connect(settings.db_path)
    try:
        complete = judge_runs(
            LoggedModel(judge, conn, purpose="eval-judge"),
            label,
            runs,
            load_cases(),
            controls,
            _reviews_file(settings),
            Decimal(str(max_usd)),
            typer.echo,
        )
    finally:
        conn.close()
    if not complete:
        raise typer.Exit(1)


def _score(text: str) -> int:
    if text.strip() not in {"1", "2", "3", "4", "5"}:
        raise typer.BadParameter("Type a number from 1 to 5.")
    return int(text)


@eval_app.command("grade")
def eval_grade(
    count: Annotated[int, typer.Option(min=1, help="Plans to score in all.")] = 20,
    case: CaseNames = None,
) -> None:
    """Score some plans yourself, to see whether the judge agrees with you.

    You see what the judge sees, and not which model made the plan. Each plan is saved
    when you have scored it, so you can stop with Ctrl+C and go on another day.
    """
    settings = Settings()
    runs = _current_runs(settings, _cases(case))
    path = _grades_file(settings)
    graded = {grade.run for grade in read_lines(path, Grade)}
    todo = plans_to_grade(runs, graded, count)
    if not todo:
        typer.echo("Nothing left to score. Compare with the judge: `gusteau eval report`.")
        return
    cases = load_cases()
    typer.echo(f"Score each plan from 1 to 5 on four questions.\n{SCALE}\n")
    for name, question in QUESTIONS.items():
        typer.echo(f"{name.upper()}: {question}\n")
    for number, run in enumerate(todo, start=1):
        assert run.plan is not None
        typer.echo(f"{'=' * 80}\nPlan {number} of {len(todo)}\n")
        typer.echo(review_message(run.plan, cases[run.case].context()) + "\n")
        while True:
            scores: dict[Question, int] = {
                name: typer.prompt(f"{name.capitalize()} (1-5)", value_proc=_score)
                for name in QUESTIONS
            }
            if typer.confirm("Save these scores?", default=True):
                break
        append_line(path, Grade(run=run.id, scores=scores))
    typer.echo("Done, thank you! Compare with the judge: `gusteau eval report`.")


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
    ids = {run.id for run in runs}
    rubric = rubric_fingerprint()
    reviews = [
        review
        for review in read_lines(_reviews_file(settings), Review)
        if review.run in ids and review.rubric == rubric
    ]
    grades = list(read_lines(_grades_file(settings), Grade))
    typer.echo(make_report(runs, reviews, grades, cases, foods))
