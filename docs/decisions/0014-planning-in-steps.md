# 0014: A local model plans the week in steps

- **Status:** accepted
- **Date:** 2026-12-30
- **Milestone:** Evals

## Context

No local model had managed to plan a week. `qwen3.5:9b` got the format right but planned two
dishes for the same meal up to nine times per plan, and sending the problems back did not
help. Each time it wrote the whole week again, for a quarter of an hour or more, and got
something else wrong. Correcting small slips in code (decision record 0013) does not touch
this.

A week in one answer is some 3,000 tokens in which everything depends on everything else.
Decision record 0005 foresaw that this might be too much for a small model, and 0004 kept
answers held to a JSON schema in reserve for the same reason.

## Decisions

1. **The model is asked for one part at a time:** the breakfasts and main dishes of the
   week, then what is eaten at each meal, then one recipe per dish. It is one conversation,
   so each question builds on the answers before it, and Ollama does not have to read the
   offers again. When an answer has a problem, only that part is asked again, at most three
   times.

2. **Each answer is held to a schema made for that very question.** Ollama lets the model
   write only what fits. The question about the week has one field per meal, and only the
   chosen dishes for that kind of meal can go there, so a meal cannot be forgotten, planned
   twice or given a dish that does not exist. A recipe can only name offers that exist, and
   none with a word from the avoid list in its name. Such mistakes used to be found and sent
   back. Now they cannot be written.

   The schema also makes the model say what it means. It chooses an offer by id and name
   ("c12 Potatis"), because with the id alone it built a chicken soup on pork and
   cucumber. Breakfasts and main dishes are two lists, because with one list it once forgot
   breakfast.

3. **Code works out what follows from the model's choices.** From when a dish is eaten it
   finds the day to cook it, how many portions it must make and how much time there is
   (`planner/schedule.py`). Without a freezer, a dish whose meals are too far apart is
   cooked twice from the same recipe; asked to move the meals instead, the model moved them
   into the same trouble again. The model writes a recipe for a number of portions, and code
   turns it into the number needed. With an energy goal, it also makes the portions up to
   40 % smaller or 60 % larger to come close to it, so a small portion does not cost
   another answer. A recipe that is still below 85 % goes back, and as in
   [0009](0009-energy-goal.md) the answer closest to the goal is kept if none reaches it.

4. **At most half of the main dishes may be built on the same source of protein.** The first
   week that was accepted had chicken in all five. An offer counts as one if the food table
   says it has much protein and is not mostly starch. The model is asked for other dishes,
   but a menu that is still too alike after three tries is used: it is dull, not wrong.

5. **The finished week passes the same check as before.** The two ways to plan can
   therefore be compared, and a mistake in the new code cannot let a bad plan through.

6. **Local models plan in steps, and Claude still writes the whole week at once.** Haiku
   manages that, with one prompt to read instead of eight. `GUSTEAU_PLAN_STYLE` or `--style`
   chooses the other way, so the evals can compare the two for any model.

7. **The model does not think before it answers in steps.** At three or four tokens a
   second, thinking takes longer than the answer. A short field for the idea behind the week
   comes before the dishes instead.

8. **The model may repeat words.** Ollama's settings for `qwen3.5` punish words that were
   used before, to stop endless repetition. The recipes came out with invented Swedish words,
   and [the model card](https://huggingface.co/Qwen/Qwen3.5-9B) warns that the penalty can mix
   languages. The schema limits the length of every list and text, so the penalty is off.

9. **Field names are in alphabetical order.** Some versions of Ollama sort them
   ([issue 18717](https://github.com/ollama/ollama/issues/18717)), and a model that must give
   an amount before the ingredient can only guess.

## Consequences

- `qwen3.5:9b` can plan a week. Asked for the whole week, it had given five answers in two
  hours on a laptop, and all were rejected. In steps, plans for the same example week
  (`march-one-store`) were accepted after 24 and 34 minutes, and one for two people without
  a freezer (`june-two-no-freezer`) after 32. These were trial runs while the questions were
  being worked out, on a cloud computer with four processor cores that writes about as fast
  as the laptop. The first proper run, on the laptop, was accepted after 28 minutes and is in
  the [eval results](../eval-results.md).
- The mistakes it still makes are small and local: a portion that is too small, or grams of
  something sold by the piece. Each costs one new recipe, two or three minutes.
- The second plan for `march-one-store` reaches 97 % of its energy goal, with 119 g of
  protein of the 120 wanted. Its food costs about 109 kr a day by the evals' estimate, and
  that of the plan from the laptop 117, against 88 for Haiku. The model sees the prices of the
  offers but is never told what a dish comes to.
- Without an energy goal it plans too little food, as Haiku does (0009): about 1,100 kcal a
  day in the week without a freezer.
- Three of the nine recipes in that week had half a tablespoon of salt or more per portion.
  Code now makes that a pinch. Other amounts that are wrong but possible still pass.
- The food is plain, and now and then odd: one plan serves banana with a chickpea stew. Code cannot tell, so such a plan passes. The judge in the evals (0010) may.
- A main dish is for both lunch and dinner, and a breakfast only for breakfast. That is
  simpler than the whole-week prompt, where a dish may cover any meals.
- There are two ways to plan to keep working. They share the description of the week and the
  final check, and the fingerprint of an eval run covers the questions and the schemas, so a
  change to either way only makes its own runs out of date.
