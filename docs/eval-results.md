# Eval results, December 2026

The output of `gusteau eval report` for the made-up example weeks in
`src/gusteau/evals/cases/`: three plans per week with each Claude model at its default
effort, and one of the weeks with the local models. Prices and nutrition are estimates for
comparing models; [decision record 0008](decisions/0008-evals.md) explains how they are
made. The margins show how much an average would move if the same weeks were run again, not
how other weeks would turn out. The week `october-vegetarian` has no breakfasts, so its
energy is for two meals a day.

## What the results show

- Five of Haiku's first answers, most of them thinking, were longer than the planner's limit
  of 16,000 tokens. With 32,000 every plan was accepted, though often not at the first
  attempt. Sonnet's were all accepted at the first attempt.
- Haiku plans too little food unless code checks it. In the two weeks with an energy goal it
  first reached about two thirds of it. Now code adds up the energy and
  [sends such a week back](decisions/0009-energy-goal.md), and the plans reach about
  nine tenths. Sonnet lands about a tenth above the goal without help. In the weeks without a
  goal nothing is checked, and in three of those four Haiku still plans less than Sonnet.
- Sonnet costs about eight times as much, which for one plan a week is about 4 dollars a year.
- The local models ran on a laptop without a graphics card. `qwen3.5:4b` did not manage a plan
  in the right format in five attempts. `qwen3.5:9b` did in four of five, but every plan broke
  at least nine rules, mostly by planning two dishes for the same meal, and sending the
  problems back did not help. It took two hours.
- Asked for the same week [in steps](decisions/0014-planning-in-steps.md), `qwen3.5:9b`
  had a plan accepted in 28 minutes. It reached 98 % of the energy goal, and only one recipe
  had to be written again. The food cost about 117 kr a day, against 88 for Haiku and 86 for
  Sonnet in that week. It is a single plan, so it shows that the model can do it, not how
  often.

The food table behind the energy figures is rough, so don't read anything into small
differences here either.

## After the changes

The first run led to a higher output limit and
[a check of the energy](decisions/0009-energy-goal.md). Of Haiku's 18 plans, only the nine
that these changes could have altered were made again: five that had been cut off and four
with too little food. The other nine, and the plans of Sonnet and `qwen3.5:4b`, are from the
first run on 23 December. `qwen3.5:9b` was added on 30 December.

`qwen3.5:9b` wrote between 3 and 4 tokens a second on a laptop without a graphics card. Its
first answer had the wrong format. The next four broke 10, 18, 9 and 10 rules.

The rows marked "in steps" are from the same laptop and day, after the planner learnt to ask a
local model for [one part of the week at a time](decisions/0014-planning-in-steps.md). The plan
took ten answers: one for the dishes, one for the week and eight for the seven recipes, since
one had too little food in a portion and was sent back. Code corrected six small slips, all of
them ingredients that the model wrongly believed were in the pantry.

A report made today leaves out two of Haiku's plans. They were sent back for slips that
[code now corrects](decisions/0013-small-slips.md), so they would be made differently today.
They are still in the tables below.

### Following the rules

| Model | Weeks | Accepted | Accepted at once | Cut off | Rule breaks in first answer | Seconds | API cost per plan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `claude:claude-haiku-5-5` | 6 | 18/18 (82% to 100%) | 10/18 (34% to 75%) | 0 | 0.4 ± 0.2 | 76 ± 8 | $0.0097 ± 0.0013 |
| `claude:claude-sonnet-5-6` | 6 | 18/18 (82% to 100%) | 18/18 (82% to 100%) | 0 | 0.0 ± 0.0 | 48 ± 2 | $0.0809 ± 0.0049 |
| `ollama:qwen3.5:4b` | 1 | 0/1 (0% to 79%) | 0/1 (0% to 79%) | 0 | 1.0 | 2056 | $0.0000 |
| `ollama:qwen3.5:9b` | 1 | 0/1 (0% to 79%) | 0/1 (0% to 79%) | 0 | 1.0 | 7227 | $0.0000 |
| `ollama:qwen3.5:9b (in steps)` | 1 | 1/1 (21% to 100%) | 0/1 (0% to 79%) | 0 | 1.0 | 1661 | $0.0000 |

Cut off: the answer did not fit in the planner's limit of 32,000 tokens. Its rule breaks are not known and not counted.

### The food (accepted plans only)

| Model | Plans | kr/person/day | kcal/person/day | kr/1,000 kcal | Protein g/person/day | Dishes | Offers used | Ingredients recognised |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `claude:claude-haiku-5-5` | 18 | 72 ± 4 | 1753 ± 65 | 41 ± 2 | 100 ± 5 | 6 ± 0 | 19 ± 1 | 100 ± 0 % |
| `claude:claude-sonnet-5-6` | 18 | 71 ± 3 | 2082 ± 45 | 35 ± 1 | 115 ± 3 | 6 ± 0 | 22 ± 1 | 100 ± 1 % |
| `ollama:qwen3.5:9b (in steps)` | 1 | 117 | 2361 | 50 | 131 | 5 | 21 | 100 % |

The models do not have accepted plans for the same weeks, so these averages are not comparable. Compare week by week in the last table, or choose common weeks with `--case`.

### Week by week

| Week | Model | Accepted | kr/person/day | kcal/person/day | Protein g/person/day | Dishes |
| --- | --- | --- | --- | --- | --- | --- |
| december-two-stores | `claude:claude-haiku-5-5` | 3/3 | 108 ± 10 | 2041 ± 293 | 106 ± 9 | 7 ± 0 |
| december-two-stores | `claude:claude-sonnet-5-6` | 3/3 | 57 ± 7 | 2066 ± 89 | 85 ± 2 | 5 ± 1 |
| january-few-offers | `claude:claude-haiku-5-5` | 3/3 | 37 ± 3 | 1165 ± 205 | 74 ± 14 | 3 ± 0 |
| january-few-offers | `claude:claude-sonnet-5-6` | 3/3 | 51 ± 3 | 1568 ± 127 | 93 ± 4 | 4 ± 1 |
| june-two-no-freezer | `claude:claude-haiku-5-5` | 3/3 | 56 ± 4 | 1314 ± 66 | 79 ± 6 | 8 ± 0 |
| june-two-no-freezer | `claude:claude-sonnet-5-6` | 3/3 | 69 ± 5 | 1588 ± 141 | 92 ± 7 | 9 ± 1 |
| march-one-store | `claude:claude-haiku-5-5` | 3/3 | 88 ± 7 | 2201 ± 52 (goal 2400) | 138 ± 9 (goal 120) | 5 ± 2 |
| march-one-store | `claude:claude-sonnet-5-6` | 3/3 | 86 ± 10 | 2679 ± 156 (goal 2400) | 161 ± 11 (goal 120) | 4 ± 1 |
| march-one-store | `ollama:qwen3.5:4b` | 0/1 | - | - (goal 2400) | - (goal 120) | - |
| march-one-store | `ollama:qwen3.5:9b` | 0/1 | - | - (goal 2400) | - (goal 120) | - |
| march-one-store | `ollama:qwen3.5:9b (in steps)` | 1/1 | 117 | 2361 (goal 2400) | 131 (goal 120) | 5 |
| october-vegetarian | `claude:claude-haiku-5-5` | 3/3 | 54 ± 8 | 1275 ± 103 | 56 ± 13 (goal 60) | 8 ± 1 |
| october-vegetarian | `claude:claude-sonnet-5-6` | 3/3 | 58 ± 6 | 1563 ± 51 | 77 ± 1 (goal 60) | 8 ± 1 |
| september-avoid-and-goals | `claude:claude-haiku-5-5` | 3/3 | 92 ± 15 | 2520 ± 70 (goal 2800) | 148 ± 20 (goal 150) | 4 ± 1 |
| september-avoid-and-goals | `claude:claude-sonnet-5-6` | 3/3 | 103 ± 5 | 3026 ± 32 (goal 2800) | 186 ± 11 (goal 150) | 4 ± 0 |

## Haiku before the changes

### Following the rules

| Model | Weeks | Accepted | Accepted at once | Cut off | Rule breaks in first answer | Seconds | API cost per plan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `claude:claude-haiku-5-5` | 6 | 13/18 (49% to 88%) | 9/18 (29% to 71%) | 5 | 2.1 ± 3.4 | 67 ± 6 | $0.0079 ± 0.0010 |

Cut off: the answer did not fit in the planner's limit of 16,000 tokens. Its rule breaks are not known and not counted.

### The food (accepted plans only)

| Model | Plans | kr/person/day | kcal/person/day | kr/1,000 kcal | Protein g/person/day | Dishes | Offers used | Ingredients recognised |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `claude:claude-haiku-5-5` | 13 | 67 ± 4 | 1562 ± 101 | 42 ± 3 | 94 ± 6 | 6 ± 0 | 17 ± 1 | 100 ± 1 % |

### Week by week

| Week | Model | Accepted | kr/person/day | kcal/person/day | Protein g/person/day | Dishes |
| --- | --- | --- | --- | --- | --- | --- |
| december-two-stores | `claude:claude-haiku-5-5` | 3/3 | 108 ± 10 | 2041 ± 293 | 106 ± 9 | 7 ± 0 |
| january-few-offers | `claude:claude-haiku-5-5` | 2/3 | 38 ± 3 | 1195 ± 341 | 77 ± 21 | 3 ± 0 |
| june-two-no-freezer | `claude:claude-haiku-5-5` | 1/3 | 53 | 1381 | 78 | 8 |
| march-one-store | `claude:claude-haiku-5-5` | 2/3 | 68 ± 16 | 1584 ± 28 (goal 2400) | 108 ± 12 (goal 120) | 4 ± 1 |
| october-vegetarian | `claude:claude-haiku-5-5` | 3/3 | 54 ± 8 | 1275 ± 103 | 56 ± 13 (goal 60) | 8 ± 1 |
| september-avoid-and-goals | `claude:claude-haiku-5-5` | 2/3 | 85 ± 4 | 1894 ± 51 (goal 2800) | 140 ± 4 (goal 150) | 4 ± 0 |
