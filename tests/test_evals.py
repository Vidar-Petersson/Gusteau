"""Evals: the example weeks, the runner, the measures, the judge and the report."""

from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from planning import context, dish, item, offer, servings, valid_plan
from stepwise import menu, recipes, week
from typer.testing import CliRunner

from gusteau import db
from gusteau.cli import app
from gusteau.config import PlanStyle
from gusteau.evals.cases import Case, CaseError, load_cases, parse_offer, pick_cases
from gusteau.evals.grade import Grade, plans_to_grade
from gusteau.evals.judge import (
    QUESTIONS,
    Review,
    Scores,
    judge_runs,
    review,
    review_message,
    rubric_fingerprint,
    swap_steps,
)
from gusteau.evals.measures import measure, unknown_ingredients
from gusteau.evals.report import estimate, make_report, share_interval, weighted_kappa
from gusteau.evals.results import Outcome, Round, Run, append_line, read_lines
from gusteau.evals.runner import is_current, prompt_fingerprint, run_case, run_cases
from gusteau.llm import AssistantMessage, FakeModel, LLMError, Reply, StopReason, Usage
from gusteau.offers.models import Chain, DealKind
from gusteau.planner import Catalogue, PlanContext, Quantity, WeekPlan, check_plan
from gusteau.planner.agent import MAX_TOKENS
from gusteau.planner.foods import Food, FoodTable, load_foods
from gusteau.planner.quantity import Dimension
from gusteau.preferences import Preferences, Weekday

SUNDAY = date(2026, 12, 20)


@pytest.fixture
def case() -> Case:
    """An example week in which ``valid_plan`` follows every rule."""
    return Case(
        name="test-week",
        about="For tests.",
        start=SUNDAY,
        preferences=Preferences(),
        pantry=("Havregryn", "Salt", "Olivolja"),
        recent=("Tacos",),
        offers={
            Chain.COOP: {
                "Kött": ("Kycklingfilé | ca 900 g | 89,90 kr/kg",),
                "Skafferi": ("Krossade tomater | 400 g | 3 för 25 kr", "Pasta | 500 g | 15 kr"),
            },
            Chain.ICA: {
                "Frukt & grönt": ("Gul lök | 1 kg | 10:-",),
                "Mejeri": ("Ägg | 12-pack | 2 för 50 kr",),
            },
        },
    )


def submit(plan: WeekPlan, usage: Usage | None = None) -> Reply:
    return FakeModel.calls(("submit_plan", plan.model_dump(mode="json")), usage=usage)


def good_plan(case: Case) -> WeekPlan:
    return valid_plan(case.context().catalogue)


def bad_plan(case: Case) -> WeekPlan:
    """Friday's and Saturday's dinners are missing."""
    plan = good_plan(case)
    return plan.model_copy(update={"dishes": [d for d in plan.dishes if d.name != "Omelett"]})


# --- example weeks -----------------------------------------------------------------------


def test_the_example_weeks_load_and_have_offers() -> None:
    cases = load_cases()
    assert len(cases) == 6
    for case in cases.values():
        context = case.context()
        assert context.catalogue.offers
        assert context.days[0] in case.preferences.cooking_days, "a plan starts by cooking"
        for word in case.preferences.avoid:
            assert not any(word in name.casefold() for name in case.pantry)


def plain_plan(case: Case) -> WeekPlan:
    """The dullest plan that follows every rule: the same fresh dish at every such meal."""
    week = case.context().days
    people = case.preferences.people
    return WeekPlan(
        summary="Tråkigt men tillåtet.",
        dishes=[
            dish(
                f"Havregrynsgröt till {meal}",
                servings(*(f"{day} {meal}" for day in week)),
                [item("Havregryn", 7 * people, "dl", "buy"), item("Banan", 7, "st", "buy")],
                minutes=10,
                portions=7 * people,
            )
            for meal in case.preferences.meals
        ],
    )


@pytest.mark.parametrize("name", list(load_cases()))
def test_every_example_week_can_be_solved_but_not_by_an_empty_plan(name: str) -> None:
    case = load_cases()[name]
    assert check_plan(plain_plan(case), case.context()) == []
    assert check_plan(WeekPlan(summary="", dishes=[]), case.context())


def test_the_example_weeks_have_no_brands_or_stores() -> None:
    for case in load_cases().values():
        for found in case.context().catalogue.offers.values():
            assert (found.brand, found.store_id) == (None, "example")


def test_an_offer_line_is_read_with_its_comparison_price() -> None:
    found = parse_offer("Pasta | 500 g | 2 för 25 kr | member", Chain.COOP, "Skafferi", SUNDAY)
    assert (found.name, found.package, found.member_only) == ("Pasta", "500 g", True)
    assert found.deal.kind is DealKind.FIXED
    assert found.comparison_price == "25 kr/kg"
    assert found.valid_to == date(2026, 12, 26)


@pytest.mark.parametrize("line", ["Pasta | 500 g", "Pasta | 500 g | billigt", "A | - | 5 kr | x"])
def test_a_badly_written_offer_line_is_an_error(line: str) -> None:
    with pytest.raises(CaseError):
        parse_offer(line, Chain.COOP, "Skafferi", SUNDAY)


def test_an_unknown_week_is_an_error_that_lists_the_weeks() -> None:
    with pytest.raises(CaseError, match="december-two-stores"):
        pick_cases(["july"])


# --- the runner --------------------------------------------------------------------------


def test_a_run_keeps_the_plan_and_what_each_round_used(case: Case) -> None:
    usage = Usage(input_tokens=100, output_tokens=50)
    model = FakeModel([submit(bad_plan(case), usage), submit(good_plan(case), usage)])
    run = run_case(model, case, repeat=1, label="fake:a")
    assert run.outcome is Outcome.ACCEPTED
    assert run.plan == good_plan(case)
    assert [len(r.problems) for r in run.rounds] == [1, 0]
    assert "friday dinner" in run.rounds[0].problems[0]
    assert run.rounds[0].prompt_tokens == 100
    assert run.cost_usd == 0
    assert run.rounds[0].submitted == (bad_plan(case).model_dump(mode="json"),)
    assert not run.rounds[1].submitted, "the plan is already in the run"


def test_a_week_can_be_planned_in_steps(case: Case, tmp_path: Path) -> None:
    ctx, path, lines = case.context(), tmp_path / "runs.jsonl", list[str]()
    replies = [menu(mains=[]), menu(), week(ctx), *recipes()]
    model, style = FakeModel(replies), PlanStyle.STEPS
    assert run_cases(model, "fake:a", [case], 1, path, Decimal(1), lines.append, style)
    [run] = read_lines(path, Run)
    assert run.outcome is Outcome.ACCEPTED
    assert [r.step for r in run.rounds[:3]] == ["dishes", "dishes", "week"]
    assert run.rounds[0].problems
    assert "Billigt." in run.rounds[0].submitted[0]["text"]
    assert any(line.startswith("week: ") for line in lines), "slow models need a sign of life"
    assert is_current(run, case)
    assert run.fingerprint != prompt_fingerprint(case)
    report = make_report([run], [], [], {case.name: case}, load_foods())
    assert "| 1/1 (21% to 100%) | 0/1 (0% to 79%) | 0 | 1.0 | 0.0 |" in report

    again = FakeModel([])
    assert run_cases(again, "fake:a", [case], 1, path, Decimal(1), lines.append, style)
    assert not again.requests, "it is made already"


def test_a_slip_that_code_corrects_is_noted_but_is_no_problem(case: Case) -> None:
    plan = good_plan(case)
    twice = [plan.dishes[0], *(d.model_copy(update={"name": "Soppa"}) for d in plan.dishes[1:3])]
    slip = plan.model_copy(update={"dishes": [*twice, *plan.dishes[3:]]})
    run = run_case(FakeModel([submit(slip)]), case, repeat=1, label="fake:a")
    [only] = run.rounds
    assert (only.problems, only.fixes) == ((), ("Another dish called Soppa is now Soppa (2).",))
    assert run.plan is not None
    assert run.plan.dishes[2].name == "Soppa (2)"
    report = make_report([run], [], [], {case.name: case}, load_foods())
    assert "| 0.0 | 1.0 |" in report


@pytest.mark.parametrize(
    ("stop", "outcome"),
    [
        (StopReason.MAX_TOKENS, Outcome.TRUNCATED),
        (StopReason.REFUSAL, Outcome.REFUSED),
        (StopReason.END, Outcome.REJECTED),
    ],
)
def test_a_run_without_a_plan_says_how_it_ended(
    case: Case, stop: StopReason, outcome: Outcome
) -> None:
    reply = Reply(AssistantMessage(text="Nej."), stop, Usage())
    run = run_case(FakeModel([reply] * 5), case, repeat=1, label="fake:a")
    assert (run.outcome, run.plan) == (outcome, None)
    assert run.rounds[0].problems


def test_runs_already_made_are_not_made_again(case: Case, tmp_path: Path) -> None:
    path, lines = tmp_path / "evals" / "runs.jsonl", list[str]()
    limit = Decimal(1)
    first = FakeModel([submit(good_plan(case))])
    assert run_cases(first, "fake:a", [case], 1, path, limit, lines.append)
    second = FakeModel([submit(good_plan(case))])
    assert run_cases(second, "fake:a", [case], 2, path, limit, lines.append)
    assert len(second.requests) == 1
    assert [run.repeat for run in read_lines(path, Run)] == [1, 2]


def test_only_answers_cut_off_by_a_lower_limit_are_made_again(case: Case, tmp_path: Path) -> None:
    path, lines = tmp_path / "runs.jsonl", list[str]()
    cut_off = a_run(case, "fake:a", 1, ok=False)
    cut_off = cut_off.model_copy(update={"outcome": Outcome.TRUNCATED})
    now = cut_off.model_copy(update={"max_tokens": MAX_TOKENS, "repeat": 2})
    for run in (cut_off, now, a_run(case, "fake:a", 3)):
        append_line(path, run)
    model = FakeModel([submit(good_plan(case))])
    assert run_cases(model, "fake:a", [case], 3, path, Decimal(1), lines.append)
    *_, made = read_lines(path, Run)
    assert (made.repeat, made.outcome, made.max_tokens) == (1, Outcome.ACCEPTED, MAX_TOKENS)
    assert [is_current(run, case) for run in read_lines(path, Run)] == [False, True, True, True]


def test_only_plans_the_energy_check_would_send_back_are_made_again() -> None:
    week = load_cases()["march-one-store"]
    before = a_run(week, "fake:a", 1)
    assert not is_current(before, week), "seven bowls of porridge are far from the goal"
    assert is_current(before.model_copy(update={"energy_checked": True}), week)
    no_goal = load_cases()["december-two-stores"]
    assert is_current(a_run(no_goal, "fake:a", 1), no_goal)


def test_only_answers_sent_back_for_slips_alone_are_made_again(case: Case) -> None:
    fine = a_run(case, "fake:a", 1)
    slip = "Gröt makes 1 portions, but 7 meals for 1 people need 7."

    def before(*problems: str) -> Run:
        sent_back = fine.rounds[0].model_copy(update={"problems": problems})
        return fine.model_copy(update={"rounds": (sent_back, *fine.rounds)})

    assert is_current(fine, case)
    assert not is_current(before(slip), case)
    assert is_current(before(slip, "Nothing is planned for friday dinner."), case)
    assert is_current(before(slip).model_copy(update={"tidied": True}), case)


def test_a_reminder_about_energy_is_a_problem_in_its_round() -> None:
    week = load_cases()["march-one-store"]
    found = run_case(FakeModel([submit(plain_plan(week))] * 3), week, 1, "fake:a")
    assert found.outcome is Outcome.ACCEPTED
    first, second, third = found.rounds
    assert "too little food" in first.problems[0]
    assert second.problems == first.problems
    assert not third.problems, "accepted in the end"


def test_a_model_that_cannot_be_reached_is_not_counted_as_a_bad_plan(
    case: Case, tmp_path: Path
) -> None:
    path, lines = tmp_path / "runs.jsonl", list[str]()
    assert not run_cases(FakeModel([]), "fake:a", [case], 5, path, Decimal(1), lines.append)
    assert not list(read_lines(path, Run))
    assert sum("not counted" in line for line in lines) == 2, "stops after two in a row"


def test_a_run_stops_at_the_spending_limit(case: Case, tmp_path: Path) -> None:
    usage = Usage(output_tokens=1_000_000)  # 0.50 dollars with Haiku
    model = FakeModel(
        [submit(good_plan(case), usage)] * 3, backend="claude", model="claude-haiku-5-5"
    )
    path, lines = tmp_path / "runs.jsonl", list[str]()
    assert not run_cases(model, "claude:a", [case], 3, path, Decimal("0.6"), lines.append)
    assert len(list(read_lines(path, Run))) == 2
    assert "limit" in lines[-1]


@pytest.mark.parametrize("name", ["test-week", "march-one-store"])
def test_the_limit_also_holds_between_the_rounds_of_a_plan(
    name: str, case: Case, tmp_path: Path
) -> None:
    # The first plan breaks a rule. The second only has too little food, so the planner would
    # settle for it if the model could not be reached, but not if the money is spent.
    week = {**load_cases(), case.name: case}[name]
    first = bad_plan(week) if week is case else plain_plan(week)
    reply = submit(first, Usage(output_tokens=1_000_000))
    model = FakeModel([reply] * 5, backend="claude", model="claude-haiku-5-5")
    path, lines = tmp_path / "runs.jsonl", list[str]()
    assert not run_cases(model, "claude:a", [week], 3, path, Decimal("0.4"), lines.append)
    assert len(model.requests) == 1
    assert lines[-1] == "Stopped: $0.50 spent, and the limit is $0.40."
    assert not list(read_lines(path, Run)), "a plan cut short by the limit is not counted"


def test_a_model_without_a_known_price_is_not_run(case: Case, tmp_path: Path) -> None:
    path, lines = tmp_path / "runs.jsonl", list[str]()
    model = FakeModel([submit(good_plan(case))], backend="claude", model="claude-new")
    assert not run_cases(model, "claude:claude-new", [case], 1, path, Decimal(5), lines.append)
    assert not model.requests, "nothing may be spent that cannot be counted"
    assert "price of claude-new is unknown" in lines[-1]


def test_the_fingerprint_follows_the_prompt(case: Case) -> None:
    same = case.model_copy(update={"about": "Another reason."})
    changed = case.model_copy(update={"pantry": ("Salt",)})
    assert prompt_fingerprint(same) == prompt_fingerprint(case)
    assert prompt_fingerprint(changed) != prompt_fingerprint(case)


# --- foods and measures ------------------------------------------------------------------


def food(
    name: str, *words: str, kcal: int = 100, protein: int = 10, kr: int = 50, **more: Any
) -> Food:
    values = {"kcal": kcal, "protein": protein, "kr_per_kg": kr, "source": None, **more}
    return Food.model_validate({"name": name, "words": words or (name.casefold(),), **values})


FOODS = FoodTable(
    (
        food("Tomat", "tomat", "tomater"),
        food("Krossade tomater"),
        food("Ris"),
        food("Ägg", g_per_st=60),
        food("Spenat"),
        food("Kaffe"),
        food("Mjölk", g_per_dl=103),
    )
)


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("Tomater", "Tomat"),
        ("krossade tomater", "Krossade tomater"),
        ("körsbärstomater", "Tomat"),
        ("Babyspenat, färsk (65 g)", "Spenat"),
        ("ris till servering", "Ris"),
        ("lakrits", None),
        ("pålägg", None),
    ],
)
def test_ingredient_names_are_recognised(name: str, found: str | None) -> None:
    match = FOODS.find(name)
    assert (match.name if match else None) == found


def test_every_word_in_the_food_table_finds_its_own_food() -> None:
    table = load_foods()
    for entry in table.foods:
        for word in entry.words:
            assert table.find(word) == entry, word


def test_the_food_table_has_sensible_values() -> None:
    for entry in load_foods().foods:
        assert 0 <= entry.kcal <= 900, entry.name  # pure fat has about 900
        assert entry.protein * 4 <= entry.kcal * Decimal("1.2") + 5, entry.name
        assert 0 <= entry.kr_per_kg <= 400, entry.name
        assert 0 < entry.edible <= 1, entry.name


def test_the_food_table_knows_the_food_in_the_example_weeks() -> None:
    known = {"Läsk", "Lösgodis", "Naturgodis"}  # sweets, which no plan should need
    names = {o.name for c in load_cases().values() for o in c.context().catalogue.offers.values()}
    pantry = {name for c in load_cases().values() for name in c.pantry}
    assert {name for name in names | pantry if load_foods().find(name) is None} == known


def test_peel_and_bones_are_bought_but_not_eaten() -> None:
    foods = FoodTable((food("Banan", edible=Decimal("0.5")),))
    snack = dish("Banan", servings("sunday lunch"), [item("Banan", 200, "g", "buy")])
    result = measure(WeekPlan(summary="", dishes=[snack]), small_week(), foods)
    assert result.kronor * 7 == pytest.approx(Decimal(10))
    assert result.kcal * 7 == pytest.approx(Decimal(100))


def test_what_counts_as_a_source_of_protein() -> None:
    foods = {name: load_foods().find(name) for name in ("kycklingfilé", "ägg", "pasta", "broccoli")}
    assert [name for name, food in foods.items() if food and food.is_protein_source] == [
        "kycklingfilé",
        "ägg",
    ]


def test_amounts_become_grams_only_when_the_table_knows_how() -> None:
    milk, eggs, rice = FOODS.find("mjölk"), FOODS.find("ägg"), FOODS.find("ris")
    assert milk and eggs and rice
    assert milk.grams(Quantity(Decimal(200), Dimension.VOLUME)) == 206
    assert eggs.grams(Quantity(Decimal(2), Dimension.COUNT)) == 120
    assert rice.grams(Quantity(Decimal(2), Dimension.VOLUME)) is None


def small_week(people: int = 1) -> PlanContext:
    offers = [
        offer(Chain.COOP, "Krossade tomater", "3 för 25 kr", "400 g"),
        offer(Chain.COOP, "Kaffe", "Köp 3 betala för 2", "500 g"),
        offer(Chain.COOP, "Mjölk", "25 % rabatt", "1 l"),
    ]
    preferences = Preferences(people=people)
    catalogue = Catalogue.build(offers, SUNDAY, preferences)
    return PlanContext(SUNDAY, preferences, catalogue, pantry=("Ris",))


def test_a_plan_is_priced_and_its_nutrition_added_up() -> None:
    ctx = small_week()
    tomatoes = next(i for i, o in ctx.catalogue.offers.items() if o.name == "Krossade tomater")
    stew = dish(
        "Gryta",
        servings("sunday dinner", "monday lunch"),
        [
            item("Krossade tomater", 1, "förp", tomatoes),  # 400 g; 25 kr, since three are bought
            item("Ris", 300, "g", "pantry"),  # free, but eaten
            item("Spenat", 100, "g", "buy"),  # 5 kr
            item("Saffran", 1, "g", "buy"),  # unknown
        ],
        cooked_on=Weekday.SUNDAY,
        portions=4,  # half of it is eaten
    )
    result = measure(WeekPlan(summary="", dishes=[stew]), ctx, FOODS)
    assert result.kronor * 7 == pytest.approx(Decimal(30))
    assert result.kcal * 7 == pytest.approx(Decimal(400))  # 800 g, 100 kcal per 100 g, half
    assert result.protein * 7 == pytest.approx(Decimal(40))
    assert (result.dishes, result.offers) == (1, 1)
    again = stew.model_copy(update={"name": "Gryta (2)"})
    assert measure(WeekPlan(summary="", dishes=[stew, again]), ctx, FOODS).dishes == 1
    assert result.recognised == Decimal("0.75")
    assert unknown_ingredients(WeekPlan(summary="", dishes=[stew]), ctx, FOODS) == ["Saffran"]


@pytest.mark.parametrize(
    ("name", "amount", "kronor"),
    [
        ("Kaffe", 3, 50),  # three of 500 g at 50 kr/kg, one of them free
        ("Kaffe", 1, 25),
        ("Mjölk", 2, Decimal("77.25")),  # 2.06 kg at 50 kr/kg, 25 % off
    ],
)
def test_offers_without_a_price_get_a_rough_one(name: str, amount: int, kronor: Decimal) -> None:
    ctx = small_week()
    source = next(i for i, o in ctx.catalogue.offers.items() if o.name == name)
    plan = WeekPlan(
        summary="",
        dishes=[dish("Fika", servings("sunday lunch"), [item(name, amount, "förp", source)])],
    )
    assert measure(plan, ctx, FOODS).kronor * 7 == pytest.approx(Decimal(kronor))


# --- the judge ---------------------------------------------------------------------------


def scores(recipes: int = 4) -> dict[str, Any]:
    one = {"reason": "Because.", "score": 4}
    return {"appeal": one, "recipes": {**one, "score": recipes}, "storage": one, "wishes": one}


def test_the_judge_does_not_see_who_planned_the_week() -> None:
    message = review_message(valid_plan(), context())
    assert "Kycklinggryta" in message
    assert "600 g Kycklingfilé" in message
    assert "claude" not in message.casefold()


def test_an_invalid_review_is_sent_back() -> None:
    judge = FakeModel(
        [
            FakeModel.text("Looks nice."),
            FakeModel.calls(("submit_review", scores(recipes=9))),
            FakeModel.calls(("submit_review", scores())),
        ]
    )
    assert review(judge, valid_plan(), context()).recipes.score == 4
    with pytest.raises(LLMError, match="no valid review"):
        review(FakeModel([FakeModel.text("Hm.")] * 3), valid_plan(), context())


def test_swapped_steps_belong_to_another_dish() -> None:
    plan = WeekPlan(
        summary="",
        dishes=[
            dish(name, [], [], portions=1).model_copy(update={"steps": [f"Laga {name}."]})
            for name in "ABC"
        ],
    )
    assert [d.steps for d in swap_steps(plan).dishes] == [["Laga B."], ["Laga C."], ["Laga A."]]


def test_every_accepted_plan_is_reviewed_once_and_a_control_added(
    case: Case, tmp_path: Path
) -> None:
    runs = [a_run(case, "fake:a", 1), a_run(case, "fake:a", 2), a_run(case, "fake:b", 1, ok=False)]
    path, lines = tmp_path / "reviews.jsonl", list[str]()

    def go(replies: int) -> FakeModel:
        judge = FakeModel([FakeModel.calls(("submit_review", scores()))] * replies)
        cases = {case.name: case}
        assert judge_runs(judge, "fake:j", runs, cases, 3, path, Decimal(1), lines.append)
        return judge

    assert len(go(3).requests) == 3  # two plans, and the week's first one with swapped steps
    assert [r.control for r in read_lines(path, Review)] == [False, False, True]
    assert not go(0).requests, "nothing is reviewed twice"


def test_the_judge_stops_at_the_spending_limit(case: Case, tmp_path: Path) -> None:
    runs = [a_run(case, "fake:a", 1), a_run(case, "fake:a", 2)]
    path, lines = tmp_path / "reviews.jsonl", list[str]()

    def go(model: str) -> FakeModel:
        reply = FakeModel.calls(("submit_review", scores()), usage=Usage(output_tokens=100_000))
        judge = FakeModel([reply] * 2, backend="claude", model=model)
        cases, limit = {case.name: case}, Decimal(1)
        assert not judge_runs(judge, "claude:j", runs, cases, 0, path, limit, lines.append)
        return judge

    assert not go("claude-new").requests
    assert "price of claude-new is unknown" in lines[-1]
    assert len(go("claude-opus-5-6").requests) == 1, "one review costs two dollars"
    assert [r.cost_usd for r in read_lines(path, Review)] == [2]


def test_the_limit_also_holds_when_a_review_is_sent_back(case: Case, tmp_path: Path) -> None:
    reply = FakeModel.text("Looks nice.", usage=Usage(output_tokens=100_000))
    judge = FakeModel([reply] * 3, backend="claude", model="claude-opus-5-6")
    path, lines = tmp_path / "reviews.jsonl", list[str]()
    runs, cases = [a_run(case, "fake:a", 1)], {case.name: case}
    assert not judge_runs(judge, "claude:j", runs, cases, 0, path, Decimal(1), lines.append)
    assert len(judge.requests) == 1
    assert lines[-1] == "Stopped: $2.00 spent, and the limit is $1.00."


# --- a person's scores --------------------------------------------------------------------


def test_plans_to_grade_are_spread_over_weeks_and_models(case: Case) -> None:
    other = load_cases()["march-one-store"]
    runs = [
        a_run(week, model, repeat)
        for week in (case, other)
        for model in ("fake:a", "fake:b")
        for repeat in (1, 2, 3)
    ]
    runs.append(a_run(case, "fake:c", 1, ok=False))
    first = plans_to_grade(runs, set(), 4)
    assert len({(run.case, run.model) for run in first}) == 4
    assert first == plans_to_grade(runs[::-1], set(), 4), "the order of the file is no matter"

    graded = {run.id for run in first}
    more = plans_to_grade(runs, graded, 8)
    assert len({(run.case, run.model) for run in more}) == 4
    assert not graded & {run.id for run in more}
    assert not plans_to_grade(runs, graded, 4), "enough are scored already"
    assert len(plans_to_grade(runs, set(), 99)) == 12, "a rejected run has no plan to score"


# --- the report --------------------------------------------------------------------------


def a_run(case: Case, model: str, repeat: int, ok: bool = True) -> Run:
    fine = Round(problems=(), prompt_tokens=10, output_tokens=5, seconds=2, cost_usd=Decimal(0))
    bad = fine.model_copy(update={"problems": ("Nothing is planned.",)})
    return Run(
        case=case.name,
        model=model,
        repeat=repeat,
        fingerprint=prompt_fingerprint(case),
        finished_at=datetime(2026, 12, 23, tzinfo=UTC),
        outcome=Outcome.ACCEPTED if ok else Outcome.REJECTED,
        rounds=(fine,) if ok else (bad,) * 5,
        plan=(
            valid_plan(case.context().catalogue) if case.name == "test-week" else plain_plan(case)
        )
        if ok
        else None,
    )


def test_an_average_counts_every_week_the_same() -> None:
    found = estimate([[10, 12, 14], [20]])
    assert found is not None
    assert found.mean == 16
    # The spread within the first week is 2; the error is 2 x sqrt(1/3 + 1) / 2 weeks.
    assert found.margin == pytest.approx(1.96 * 2 * (4 / 3) ** 0.5 / 2)


def test_an_average_without_repeats_has_no_margin() -> None:
    found = estimate([[10], [20]])
    assert found is not None
    assert (found.mean, found.margin, found.text()) == (15, None, "15")
    assert estimate([]) is None


def test_a_share_of_few_runs_is_uncertain() -> None:
    low, high = share_interval(18, 18)
    assert low == pytest.approx(0.824, abs=0.001)
    assert high == pytest.approx(1)
    low, high = share_interval(9, 18)
    assert (low + high) / 2 == pytest.approx(0.5)


def test_the_report_compares_the_models(case: Case) -> None:
    runs = [a_run(case, "fake:a", 1), a_run(case, "fake:a", 2), a_run(case, "fake:b", 1, ok=False)]
    text = make_report(runs, [], [], {case.name: case}, load_foods())
    assert "| `fake:a` | 1 | 2/2 (34% to 100%) | 2/2 (34% to 100%) | 0 | 0.0 ± 0.0 |" in text
    assert "| `fake:b` | 1 | 0/1 (0% to 79%) | 0/1 (0% to 79%) | 0 | 1.0 |" in text
    assert text.count("`fake:b`") == 2, "without a plan, b is not in the table about the food"
    assert "not comparable" not in text


def test_the_report_warns_when_models_planned_different_weeks(case: Case) -> None:
    other = load_cases()["march-one-store"]
    runs = [a_run(case, "fake:a", 1), a_run(other, "fake:b", 1)]
    text = make_report(runs, [], [], {case.name: case, other.name: other}, load_foods())
    assert "not comparable" in text
    assert "(goal 2400)" in text


def test_an_answer_that_was_cut_off_is_not_searched_for_rule_breaks(case: Case) -> None:
    cut_off = a_run(case, "fake:a", 2, ok=False)
    cut_off = cut_off.model_copy(
        update={"outcome": Outcome.TRUNCATED, "rounds": cut_off.rounds[:1]}
    )
    runs = [a_run(case, "fake:a", 1), cut_off]
    text = make_report(runs, [], [], {case.name: case}, load_foods())
    assert "| `fake:a` | 1 | 1/2 (9% to 91%) | 1/2 (9% to 91%) | 1 | 0.0 |" in text


def test_the_report_has_the_judges_scores(case: Case) -> None:
    runs = [a_run(case, "fake:a", 1), a_run(case, "fake:a", 2)]
    reviews = [
        Review(
            run=runs[0].id,
            judge="fake:j",
            rubric=rubric_fingerprint(),
            control=control,
            scores=Scores.model_validate(scores(recipes=2 if control else 4)),
            cost_usd=Decimal(0),
        )
        for control in (False, True)
    ]
    text = make_report(runs, reviews, [], {case.name: case}, load_foods())
    assert "| `fake:a` | 1 | 4.0 | 4.0 | 4.0 | 4.0 |" in text
    assert "the recipe score fell for 1 of them" in text
    assert "have not been compared with a person's" in text


def test_kappa_rewards_agreement_beyond_chance() -> None:
    assert weighted_kappa([(1, 1), (3, 3), (5, 5)]) == 1
    assert weighted_kappa([(4, 3), (4, 5), (4, 4)]) == 0, "always saying 4 tells nothing"
    assert weighted_kappa([(1, 5), (5, 1)]) == -1
    assert weighted_kappa([(4, 4), (4, 4)]) is None
    # Squared differences: 0 + 1 + 0 + 1 over the 4 plans, 66 over all 16 pairs.
    assert weighted_kappa([(1, 1), (2, 3), (4, 4), (4, 5)]) == pytest.approx(1 - 0.5 / (66 / 16))


def test_the_report_says_how_well_the_judge_agrees_with_a_person(case: Case) -> None:
    runs = [a_run(case, "fake:a", repeat) for repeat in (1, 2, 3)]
    reviews = [
        Review(
            run=run.id,
            judge="fake:j",
            rubric=rubric_fingerprint(),
            control=False,
            scores=Scores.model_validate(scores(recipes=recipes)),
            cost_usd=Decimal(0),
        )
        for run, recipes in zip(runs, (5, 2, 4), strict=True)
    ]
    grades = [
        Grade(run=run.id, scores={**dict.fromkeys(QUESTIONS, 4), "recipes": recipes})
        for run, recipes in zip(runs[:2], (3, 2), strict=True)
    ]
    text = make_report(runs, reviews, grades, {case.name: case}, load_foods())
    assert "A person scored 2 of the plans" in text
    assert "| Appeal | 2/2 (34% to 100%) | 2/2 (34% to 100%) | +0.0 | - |" in text
    assert "| Recipes | 1/2 (9% to 91%) | 1/2 (9% to 91%) | +1.0 | 0.43 |" in text


def test_results_survive_a_round_trip(case: Case, tmp_path: Path) -> None:
    path = tmp_path / "new" / "runs.jsonl"
    append_line(path, a_run(case, "fake:å", 1))
    assert list(read_lines(path, Run)) == [a_run(case, "fake:å", 1)]
    assert not list(read_lines(tmp_path / "missing.jsonl", Run))


# --- the commands ------------------------------------------------------------------------


@pytest.fixture
def data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.chdir(tmp_path)  # no stray .env
    monkeypatch.setenv("GUSTEAU_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("GUSTEAU_CLAUDE_EFFORT", raising=False)
    return tmp_path / "data"


def use_model(monkeypatch: pytest.MonkeyPatch, model: FakeModel) -> None:
    def fake(*_: object) -> FakeModel:
        return model

    monkeypatch.setattr("gusteau.evals.cli.make_model", fake)


def test_run_judge_and_report(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    week = ["--case", "december-two-stores"]
    plan = submit(plain_plan(load_cases()["december-two-stores"]))
    use_model(monkeypatch, FakeModel([plan] * 2))
    result = CliRunner().invoke(app, ["eval", "run", "--repeats", "2", *week])
    assert result.exit_code == 0, result.output
    assert "[2/2] december-two-stores #2: accepted in 1 round" in result.stdout

    use_model(monkeypatch, FakeModel([FakeModel.calls(("submit_review", scores()))] * 3))
    result = CliRunner().invoke(app, ["eval", "judge", *week])
    assert result.exit_code == 0, result.output
    assert "reviews its own plans" in result.stderr

    result = CliRunner().invoke(app, ["eval", "report"])
    assert result.exit_code == 0, result.output
    assert "| december-two-stores | `fake:scripted` | 2/2 |" in result.stdout
    assert "Scores from 1 to 5 by `fake:scripted`" in result.stdout

    with closing(db.connect(data_dir / "gusteau.db")) as conn:
        purposes = [row["purpose"] for row in conn.execute("SELECT purpose FROM llm_call")]
    assert purposes == ["eval"] * 2 + ["eval-judge"] * 3


def test_a_person_scores_plans_without_seeing_the_model(data_dir: Path) -> None:
    week = load_cases()["december-two-stores"]
    for repeat in (1, 2):
        append_line(data_dir / "evals" / "runs.jsonl", a_run(week, "fake:secret", repeat))
    grades = data_dir / "evals" / "grades.jsonl"

    # The first plan's scores are corrected; the input ends in the middle of the second.
    keys = "4\n9\n4\n4\n4\nn\n1\n2\n3\n4\ny\n5\n"
    result = CliRunner().invoke(app, ["eval", "grade"], input=keys)
    assert result.exit_code == 1
    assert "Plan 1 of 2" in result.stdout
    assert "Type a number from 1 to 5" in result.output
    assert "secret" not in result.output
    (saved,) = read_lines(grades, Grade)
    assert saved.scores == {"appeal": 1, "recipes": 2, "storage": 3, "wishes": 4}

    result = CliRunner().invoke(app, ["eval", "grade"], input="5\n5\n5\n5\n\n")
    assert result.exit_code == 0, result.output
    assert "Plan 1 of 1" in result.stdout
    assert len({grade.run for grade in read_lines(grades, Grade)}) == 2
    assert "Nothing left" in CliRunner().invoke(app, ["eval", "grade"]).stdout


def test_a_report_without_results_says_what_to_run(data_dir: Path) -> None:
    result = CliRunner().invoke(app, ["eval", "report"])
    assert result.exit_code == 1
    assert "gusteau eval run" in result.stderr


def test_unknown_ingredients_are_listed(data_dir: Path) -> None:
    case = load_cases()["march-one-store"]
    plan = plain_plan(case)
    odd = dish("Mystisk", [], [item("Drakfrukt", 1, "st", "buy")], portions=1)
    run = a_run(case, "fake:a", 1).model_copy(
        update={"plan": plan.model_copy(update={"dishes": [*plan.dishes, odd]})}
    )
    append_line(data_dir / "evals" / "runs.jsonl", run)
    result = CliRunner().invoke(app, ["eval", "report", "--unknown"])
    assert result.stdout.split() == ["1", "Drakfrukt"]
