# Eval results, 23 December 2026

The output of `gusteau eval report` for the made-up example weeks in
`src/gusteau/evals/cases/`: three plans per week with each Claude model at its default
effort, and one plan with the local model. Prices and nutrition are estimates for comparing
models; [decision record 0008](decisions/0008-evals.md) explains how they are made. The
margins show how much an average would move if the same weeks were run again, not how
other weeks would turn out. The week `october-vegetarian` has no breakfasts, so its energy
is for two meals a day.

### Following the rules

| Model | Weeks | Accepted | Accepted at once | Cut off | Rule breaks in first answer | Seconds | API cost per plan |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `claude:claude-haiku-5-5` | 6 | 13/18 (49% to 88%) | 9/18 (29% to 71%) | 5 | 2.1 ± 3.4 | 67 ± 6 | $0.0079 ± 0.0010 |
| `claude:claude-sonnet-5-6` | 6 | 18/18 (82% to 100%) | 18/18 (82% to 100%) | 0 | 0.0 ± 0.0 | 48 ± 2 | $0.0809 ± 0.0049 |
| `ollama:qwen3.5:4b` | 1 | 0/1 (0% to 79%) | 0/1 (0% to 79%) | 0 | 1.0 | 2056 | $0.0000 |

Cut off: the answer did not fit in the planner's limit of 16,000 tokens. Its rule breaks are not known and not counted.

### The food (accepted plans only)

| Model | Plans | kr/person/day | kcal/person/day | kr/1,000 kcal | Protein g/person/day | Dishes | Offers used | Ingredients recognised |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `claude:claude-haiku-5-5` | 13 | 67 ± 4 | 1562 ± 101 | 42 ± 3 | 94 ± 6 | 6 ± 0 | 17 ± 1 | 100 ± 1 % |
| `claude:claude-sonnet-5-6` | 18 | 71 ± 3 | 2082 ± 45 | 35 ± 1 | 115 ± 3 | 6 ± 0 | 22 ± 1 | 100 ± 1 % |

### Week by week

| Week | Model | Accepted | kr/person/day | kcal/person/day | Protein g/person/day | Dishes |
| --- | --- | --- | --- | --- | --- | --- |
| december-two-stores | `claude:claude-haiku-5-5` | 3/3 | 108 ± 10 | 2041 ± 293 | 106 ± 9 | 7 ± 0 |
| december-two-stores | `claude:claude-sonnet-5-6` | 3/3 | 57 ± 7 | 2066 ± 89 | 85 ± 2 | 5 ± 1 |
| january-few-offers | `claude:claude-haiku-5-5` | 2/3 | 38 ± 3 | 1195 ± 341 | 77 ± 21 | 3 ± 0 |
| january-few-offers | `claude:claude-sonnet-5-6` | 3/3 | 51 ± 3 | 1568 ± 127 | 93 ± 4 | 4 ± 1 |
| june-two-no-freezer | `claude:claude-haiku-5-5` | 1/3 | 53 | 1381 | 78 | 8 |
| june-two-no-freezer | `claude:claude-sonnet-5-6` | 3/3 | 69 ± 5 | 1588 ± 141 | 92 ± 7 | 9 ± 1 |
| march-one-store | `claude:claude-haiku-5-5` | 2/3 | 68 ± 16 | 1584 ± 28 (goal 2400) | 108 ± 12 (goal 120) | 4 ± 1 |
| march-one-store | `claude:claude-sonnet-5-6` | 3/3 | 86 ± 10 | 2679 ± 156 (goal 2400) | 161 ± 11 (goal 120) | 4 ± 1 |
| march-one-store | `ollama:qwen3.5:4b` | 0/1 | - | - (goal 2400) | - (goal 120) | - |
| october-vegetarian | `claude:claude-haiku-5-5` | 3/3 | 54 ± 8 | 1275 ± 103 | 56 ± 13 (goal 60) | 8 ± 1 |
| october-vegetarian | `claude:claude-sonnet-5-6` | 3/3 | 58 ± 6 | 1563 ± 51 | 77 ± 1 (goal 60) | 8 ± 1 |
| september-avoid-and-goals | `claude:claude-haiku-5-5` | 2/3 | 85 ± 4 | 1894 ± 51 (goal 2800) | 140 ± 4 (goal 150) | 4 ± 0 |
| september-avoid-and-goals | `claude:claude-sonnet-5-6` | 3/3 | 103 ± 5 | 3026 ± 32 (goal 2800) | 186 ± 11 (goal 150) | 4 ± 0 |
