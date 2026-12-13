# 0003: Preferences, pantry and seasonal data

- **Status:** accepted
- **Date:** 2026-12-13
- **Milestone:** M2

## Context

The planner needs to know three things besides the week's offers: what is in season,
what the user wants, and what is already at home. Each could be anything from free text
for the LLM to a detailed data model. The choice decides what code can check, and what
evals can later measure.

## Decisions

1. **Seasonal produce is a static table in the package** (`seasonal/produce.json`).
   There is no open, machine-readable Swedish dataset. About 50 items list the months
   they are harvested fresh in southern Sweden and the months they are sold from
   storage; any other month they are imported. The table was drafted with an LLM and
   spot-checked against the EU Commission's seasonal calendar, and says so in the file.
   Tests check its structure, not its horticulture.

2. **Preferences are a hybrid.** Structured fields cover what code can reason about:
   meals per day, lunchbox and batch-cooking days, how long food may stay in the fridge,
   cooking time, member prices, equipment, foods to avoid and nutrition goals. One
   free-text field, `notes_for_chef`, goes to the LLM as written, for everything else.
   Pure free text would be flexible but impossible to validate or evaluate; a field for
   everything would be rigid.

3. **The pantry is a plain list of names, without quantities.** Quantities would let the
   planner subtract what is at home, but nobody keeps them up to date. A list of names
   ("ris", "olivolja") is enough to keep staples off the shopping list.

4. **Preferences are one Pydantic model, stored as JSON in SQLite, and edited as YAML.**
   `gusteau prefs edit` opens the YAML in `$EDITOR`, with each field's description as a
   comment, validates it on save and reopens it with the error if it is invalid. Unknown
   keys are errors, so typos are caught. The web page (M5) will edit the same model in
   the same table, so nothing needs to move. The alternative, a YAML file outside the
   database, would have had to be migrated in M5.

## Consequences

- Adding a preference is one field with a description; the YAML, validation and storage
  follow from the model.
- The seasonal table may be wrong in places; it is easy to correct in one line per item.
- Without quantities the planner cannot know when a staple runs out; the user removes it
  with `gusteau pantry remove`.
