# Decision records

Short notes on design choices: what we decided, what else we considered and why.
One file per decision, numbered in order. A decision that is later changed gets a new
record that supersedes the old one, so the history of the reasoning is kept.

| # | Decision |
|---|---|
| [0001](0001-offer-ingestion.md) | How weekly offers are fetched, parsed and stored |
| [0002](0002-ica-offers-from-the-browser.md) | ICA's offers come from the user's browser, not a script |
| [0003](0003-preferences-and-pantry.md) | Preferences, pantry and seasonal data |
| [0004](0004-llm-layer.md) | The LLM layer: one interface, Claude and a local model |
| [0005](0005-weekly-planner.md) | The weekly planner: the model chooses, code checks and counts |
| [0006](0006-web-page.md) | The web page: server-rendered, no login, guarded against other sites |
| [0007](0007-weekly-email.md) | The weekly run: Coop only, by email, from the Raspberry Pi |
| [0008](0008-evals.md) | Evals: the real planner on made-up weeks, measured by code first |
| [0009](0009-energy-goal.md) | Code adds up the energy and sends a week with too little food back |
| [0010](0010-judge.md) | A language model judges the plans, and a person checks the judge |
| [0011](0011-docker.md) | Docker images built by CI, fetched by the Raspberry Pi once a week |
| [0012](0012-demo-page.md) | A handwritten demo page on GitHub Pages |
| [0013](0013-small-slips.md) | Code corrects small slips in a plan instead of sending it back |
| [0014](0014-planning-in-steps.md) | A local model plans the week in steps |
