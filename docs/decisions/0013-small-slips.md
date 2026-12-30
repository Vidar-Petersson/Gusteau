# 0013: Code corrects small slips in a plan instead of sending it back

- **Status:** accepted
- **Date:** 2026-12-30
- **Milestone:** Evals

## Context

`qwen3.5:9b` was the first local model to hand in plans in the right format, but none of
them was accepted. Its last four answers broke 47 rules in all. Most were real planning
mistakes, above all two dishes for the same meal. About a third were bookkeeping: eggs in
grams when they are sold in packs of twelve, onions taken from a pantry that has none, two
dishes with the same name. Claude Haiku makes such slips too, for example porridge written
as one portion but eaten on seven mornings.

A slip costs a whole new answer. That is about a cent and a minute with Haiku and up to an
hour with the local model, and the new answer may break something that was right.

## Decisions

1. **Code corrects the plan before it is checked,** in `planner/tidy.py`:

   | Slip | Correction |
   | --- | --- |
   | An offer sold by weight, volume or in a multipack, with the amount in another kind of unit | Converted with the weights in the food table |
   | From the pantry, but not in the pantry list | Bought |
   | The ingredient's name where the source should be | From the pantry if it is there, otherwise bought |
   | Fewer portions than meals | Raised, see below |
   | Two dishes with the same name | The second one gets a number |

2. **Only what the check would have objected to is changed.** A plan that passes is never
   touched, so this cannot make a good plan worse.

3. **Only slips with one sensible answer are corrected.** "1 st" of pasta may be a bag, an
   unknown offer id may mean any offer, and which of two dishes to eat on Monday is a matter
   of taste. Those still go back to the model.

4. **Too few portions can mean two things.** Either the recipe is for one occasion and must
   be made larger, or it is large enough and the number is wrong. For a recipe with energy
   $E$ that says $p$ portions but needs $n$, code looks at $E/p$ and $E/n$. If only one of
   them is a reasonable portion (100 to 1,200 kcal), that is the reading it uses. If both
   are, the plan goes back.

5. **Every correction is reported,** in the progress output and in the saved eval runs. The
   eval report counts them beside the rule breaks, so a model that leans on code does not
   look better than it is.

6. **The model is not told.** The prompt still asks for the right units and names. That
   keeps the prompt as it was, so earlier eval runs can still be compared, and it does not
   invite sloppiness.

Fixing the mistakes in the prompt was considered instead. The prompt already says all of
this, and a longer one is slower on a local model, which reads every word on the CPU.

## Consequences

- Of the saved eval runs, two of Haiku's were sent back for slips alone and will be made
  again. All 40 plans accepted so far pass through unchanged.
- This alone does not make `qwen3.5:9b` work: all four of those answers also had two
  dishes for some meal. That needs another way of asking, which is the next step.
- Saved eval runs now keep the answers that were sent back, so such mistakes can be studied
  without running the model for hours again.
- The recipe's steps are not rewritten. They may still say "330 g ägg" when the ingredient
  list says 6.
- The weight of a piece is an estimate, so a converted amount is about right, not exact.
