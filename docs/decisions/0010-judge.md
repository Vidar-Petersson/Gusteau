# 0010: A language model judges the plans, and a person checks the judge

- **Status:** accepted
- **Date:** 2026-12-23
- **Milestone:** Evals

## Context

The measures of decision record 0008 say whether a plan keeps the rules, what it costs and
what is in it. They cannot say whether the food sounds good or a recipe can be cooked. A
person can, but not for 18 plans per model every time the prompt changes. A language model
can read them all, and will always answer with a number. The question is whether the number
means anything.

## Decisions

1. **Four questions, not one grade:** is the food appealing, can the recipes be cooked,
   does it keep, and are the wishes followed. One overall score would hide which of them
   is weak. The judge writes its reason before each score and is not told which model made
   the plan.

2. **The judge is Claude Opus 5.6 by default.** It is larger than the models compared and is
   not one of them. `--model` chooses another, and the report keeps judges apart.

3. **A person scores about twenty plans, and the report shows how well the two agree.**
   `gusteau eval grade` shows the same text and the same questions as the judge gets, and
   hides the model's name. It never shows the judge's scores, since they would pull the
   person's towards them. The plans are spread evenly over weeks and models.

4. **Agreement is shown in four ways,** because each alone can mislead. The share of equal
   scores and of scores at most one apart are easy to read, but a judge that gives every
   plan a 4 gets high shares if most plans deserve a 4. Weighted kappa corrects for that:

   $$\kappa_w = 1 - \frac{\frac{1}{n}\sum_i (a_i - b_i)^2}{\frac{1}{n^2}\sum_i\sum_j (a_i - b_j)^2}$$

   where $a_i$ and $b_i$ are the judge's and the person's scores for plan $i$. It is 1 when
   they always agree and 0 when they agree no more than by chance. The mean difference
   shows a judge that is consistently kinder or stricter, which matters little when models
   are compared with each other.

5. **A cheap control is run as well.** A few plans are shown to the judge again with their
   recipe steps moved to the wrong dishes. If the recipe score does not fall, the judge is
   not reading the recipes.

6. **A person's scores belong to the plan, not to the judge's instructions.** If the
   instructions are improved, the judge scores the plans again and is compared with the same
   grades. If a question comes to mean something else, the grades must be made again.

## Consequences

- With twenty plans the agreement is a rough figure. It can show that a judge is useless
  on a question, but not that one judge is slightly better than another.
- One person's taste is the yardstick. For "appealing" that is the point; the household
  that eats the food is the one to please.
- If the instructions are changed until the judge agrees on these twenty plans, the
  agreement will look better than it is. Fresh plans must then be scored to test it.
- The judge and most of the planners are Claude models, and models tend to like text that
  resembles their own. Twenty plans are too few to rule that out.
- A question with low agreement should be left out of any conclusion about the models.
