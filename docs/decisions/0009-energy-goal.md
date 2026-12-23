# 0009: Code adds up the energy and sends a week with too little food back

- **Status:** accepted
- **Date:** 2026-12-23
- **Milestone:** Evals

## Context

The first eval run showed that Claude Haiku plans too little food. It is told the energy
goal, but reached only about two thirds of it in both weeks that had one, and nothing in
the planner noticed. Claude Sonnet reached the goal, at ten times the price. Haiku is good
enough otherwise, and adding up portions is arithmetic, which is code's job here.

## Decisions

1. **The food table moves from the evals to the planner,** and code adds up what each
   portion and each day gives. This changes decision record 0008, which kept the table for
   comparing models. It is still not shown in a plan, since a rough estimate printed next
   to exact prices would look just as exact.

2. **A week below 85 % of the goal goes back to the model.** The message says how much is
   missing and what each portion gives now, so the model gets the sums done and only has
   to decide what to add. The 15 % are there because weights and table are estimates. No
   week is sent back for having too much food.

3. **It is a softer rule than the others.** Other problems make a plan unusable; this one
   makes it thin, by a rough measure. The model gets two reminders. If the week is still
   thin after them, or no usable answer comes, the plan with the most energy so far is
   accepted, so the check can neither cost a week its plan nor swap it for a thinner one.

4. **Without a good basis there is no check.** It is left out if no energy goal is set, if
   some meals are eaten outside the plan, or if the table knows fewer than 90 % of the
   ingredients.

5. **Runs that the check would not have changed still count in the evals.** Only plans that
   would have been sent back are made again.

## Consequences

- In the eval run after this change, five of Haiku's six plans with a goal were sent back.
  One reminder was enough each time, and the six plans reach about nine tenths of the goal.
- A thin week costs one or two more rounds, with Haiku less than a cent each.
- The check is only as good as the table. An ingredient matched to the wrong food can
  hide a shortage or invent one.
- Without a goal in the preferences nothing changes, and a week may still be thin.
- Protein has a goal too, but Haiku came within about a tenth of it, so it is not checked.
