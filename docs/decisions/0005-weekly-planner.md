# 0005: The weekly planner: the model chooses, code checks and counts

- **Status:** accepted
- **Date:** 2026-12-17
- **Milestone:** M4

## Context

The planner turns the week's offers, the season, the pantry and the preferences into a
week of meals: which dishes to cook, when to cook them, which meals they cover, the
recipes, and a shopping list per store with its cost. A language model is good at the
creative part (dishes that go together, use the offers and suit the person) and
unreliable at the arithmetic (how many packages 1.2 kg is, what "3 för 25 kr" costs for
two cans). Gusteau's rule from the start is that the model chooses and code calculates.
This record says where that line goes.

## Decisions

1. **Every usable offer goes into the prompt, one line each, with a short id** (`c12`
   for Coop, `i4` for ICA). The model needs to see the whole week to choose well: what
   is cheap only shows next to everything else. Code first removes what cannot help
   (cleaning products, member prices without membership, offers that have ended), so a
   week is a few hundred lines, about 10,000 tokens. They are cached after the first
   call, so a correction round costs little. A search tool would make the model guess
   what to look for and take many more calls, which small local models handle badly.

2. **Ingredients name an offer id and the amount the recipes need; code buys the
   packages.** An ingredient is `{name, amount, unit, source}`, where `source` is an
   offer id, `pantry` or `buy`. Code parses the package size ("ca 900 g", "6x33 cl"),
   works out whole packages, rounds multi-buy deals up to the deal ("3 för 25 kr" for
   two cans means buying three), and computes the cost exactly with `Decimal`. If an
   amount is given in a unit that cannot be costed (pieces of chicken from a package
   sold by weight), the model is told which units work. Matching ingredient names to
   offers in code was rejected: "kycklingfilé" against "Kronfågel filé fryst" is a
   guess either way, and the model is better at that guess when it can see the list.

3. **Items not on offer are listed without a price.** Gusteau has no regular prices
   yet, and a price the model invents would look as exact as a computed one. The total
   reads as "offers 312 kr + 9 items at regular price". A small price list for staples
   can come later.

4. **One `submit_plan` call holds the whole week.** It has the dishes, when each is
   cooked, the meals each covers, the ingredients and short recipe steps. The shopping
   list is not part of it: code derives it from the ingredients, so the two cannot
   disagree. Splitting the work into a menu call and recipe calls would suit small
   models better, and evals will show whether a local model needs it.

   The schema keeps strict tool use's limits in mind: every field is required (a few
   may be null), so there are no optional parameters, and only one field is a union.

5. **Code checks the plan before accepting it** and sends every problem back as a
   sentence the model can act on, for a few rounds. The checks: every planned meal of
   the seven days is eaten exactly once; each dish has a portion per person and meal;
   cooked food is not eaten before it is cooked or kept longer than
   `max_fridge_days` (unless there is a freezer, and then the plan says what to freeze);
   cooking fits `batch_minutes` on batch days and `weekday_minutes` otherwise; nothing
   on the avoid list appears in a dish, ingredient or offer name; and every offer id
   and pantry item exists.

6. **Recipes are written freely, and each plan is saved.** The plan is stored in
   SQLite as one JSON document, with the offers it used as they were that week and the
   preferences it was made for, so it can be shown again after the offers change. The
   dishes of the last two weeks go into the next prompt so the menu varies. Saved plans
   are also the raw material for evals. A recipe database was rejected for v1: it is a
   project of its own and would limit what the model can do with the week's offers.

7. **The week starts on the shopping day.** A plan covers seven days from a start date,
   and the offers must be valid on that date. By default it is the next batch-cooking
   day, so the first batch of lunchboxes is cooked on day one.

## Consequences

- A plan's cost is exact for offers with a price and honest about what it leaves out.
- The model has to estimate amounts (three onions are about 450 g); code never guesses
  them for it.
- Each check is a rule evals can measure, and a plan that passes them all is usable as
  it is.
- Prompt size grows with the number of offers. If a week gets too large for a local
  model's context, the offer list can be cut to the categories that matter for meals.
