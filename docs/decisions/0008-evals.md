# 0008: Evals: the real planner on made-up weeks, measured by code first

- **Status:** accepted
- **Date:** 2026-12-23
- **Milestone:** Evals

## Context

Claude Haiku plans the week for a fraction of a cent. Would a larger model plan it better,
and could a local one do it at all? So far the answer has been reading a plan and having
an opinion. A change to the prompt has the same problem: one good plan says little,
because the next one from the same prompt is different. The evals should answer both
questions with numbers, and say how sure the numbers are.

## Decisions

1. **The planner is tested as it is.** An eval run calls the same `make_plan` as the
   weekly run, with the same prompt, checks and five rounds. A wrapper around the model
   notes each answer's problems, tokens and time. A simplified copy of the planner would
   be easier to control and would measure something nobody uses.

2. **Six made-up weeks, kept in the repository.** Fetched offers may not be published, and
   weeks that anyone can run are worth more here than realistic ones only I can run. Each
   week is there for a reason: many offers, few offers, no freezer, foods to avoid,
   nutrition goals, vegetarians in a week of cheap meat. The price is that real weeks are
   messier than these.

3. **Results are plans, not scores.** Each run is one JSON line in the data directory, with
   the plan in it. Scores are worked out when the report is made, so a better metric needs
   no new, paid runs. A fingerprint of the full prompt is saved too, and runs made with an
   older prompt are left out of the comparison. If the planner's output limit is raised, only
   the runs that the old limit cut off are made again, since the others never reached it.

4. **A call that fails is not a bad plan.** If the model cannot be reached, the run is left
   out and made again next time. A plan that is rejected, refused or cut off by the
   output limit does count against the model, since a real week would have failed too.

5. **Cost and nutrition come from a small food table.** A real plan has no price for things
   that are not on offer, so a plan that ignored every offer would look free. About 190
   everyday foods therefore have a rough price, typical weights, and energy and protein
   from the [Swedish Food Agency's food database](https://www.livsmedelsverket.se/en/about-us/open-data/food-composition-data/)
   (Livsmedelsverket, CC BY 4.0). Names are matched in code, and the report says how large a
   share of the ingredients was recognised. Decision record 0005 rejected matching names
   for the shopping list; here a wrong match blurs an average instead of buying the wrong
   thing. The estimates are used for comparing models and never shown in a real plan.
   Asking a model to estimate would cover every ingredient, but give a different answer
   each time.

6. **Every number has a margin.** Each week is planned three times. Averages show how much
   they would move if the same weeks were run again, and shares have a 95 % interval.
   With 18 plans per model only large differences show, and the report must not hide it.

## Consequences

- A change to the prompt can be tested before it plans a real week, for about ten cents.
- The six weeks are the ones the prompt will be tuned on, so numbers on them will in time
  be a little better than for real weeks.
- Code cannot tell whether the food sounds good or a recipe can be cooked, so a model that
  does well here may still plan dull weeks. A language model could judge that, but its
  scores mean little until they have been compared with a person's. That is left for a
  decision of its own.
- A tin's liquid is counted as food, and pantry goods as free. Both affect all models alike.
- A local model has 32,000 tokens of context by default, which a few correction rounds can
  fill. It may then forget the start of the conversation.
