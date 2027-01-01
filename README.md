# Gusteau

Gusteau is an AI meal planner that builds my week around what is on offer at my local ICA
and Coop. Every week it reads the current offers, asks an LLM agent to plan lunchboxes for
the school week and the rest of the week's meals, and emails me the recipes and a shopping
list split by store, with an estimated cost.

It is also a learning project, with tool-using agents, two LLM backends to switch between
(Claude and a local model via Ollama), evals, and deployment to a Raspberry Pi.

As of December 2026 the whole chain works, from fetching offers to the weekly email. It runs
on my Raspberry Pi and I use it every week. What might come next is in the
[roadmap](#roadmap).

The [demo page](https://vidar-petersson.github.io/Gusteau/) shows an example week.

![The weekly email, with a table of the meals for each day and a shopping list with prices](docs/week.png)

*The week and the start of the shopping list, as they look in the weekly email. The email is in
Swedish, and this is one of the example weeks from the evals, with made-up offers.*

## Eval results

I wanted to know whether a cheap model is good enough, so each Claude model planned the same
six example weeks three times. The two small local models only got one of the weeks.

| Model | Accepted plans | API cost per plan |
| --- | --- | --- |
| Claude Haiku 5.5, first run | 13/18 | $0.008 |
| Claude Haiku 5.5, after two changes | 18/18 | $0.010 |
| Claude Sonnet 5.6 | 18/18 | $0.081 |
| qwen3.5:4b (Ollama) | 0/1 | - |
| qwen3.5:9b (Ollama) | 0/1 | - |
| qwen3.5:9b (Ollama), planning in steps | 1/1 | - |

Five of Haiku's first answers were cut off by an output limit that was set too low, and nothing
checked that a week held enough food. With a higher limit and a check in code, Haiku does the
job at an eighth of Sonnet's price, so it is the default.

The larger local model could not plan a whole week in one answer. When it gets to plan
[in steps](docs/decisions/0014-planning-in-steps.md), one recipe at a time, it manages in 28
minutes on a laptop, though its food cost a third more than Haiku's for the same week.

The weeks are made up and there are only six of them, so only large differences show. The
[full report](docs/eval-results.md) has every week and what I learnt from them, and
[Comparing models](docs/usage.md#comparing-models) shows how to run the evals.

## How it works

```mermaid
flowchart LR
    subgraph Weekly job
        F[Fetch offers<br/>ICA + Coop] --> DB[(SQLite)]
        DB --> A[Planner agent]
        S[Seasonal table] --> A
        P[Pantry + preferences] --> A
        A -->|submit_plan| V[Validate plan]
        V --> C[Cost + shopping list<br/>computed in code]
        C --> E[Email]
    end
    W[Web page:<br/>setup + preferences] --> P
```

1. One adapter per store turns that chain's offer data into a common `Offer` model,
   and the offers are cached in SQLite.
2. An LLM agent gets the week's offers, the seasonal table, my pantry and preferences in
   its prompt, and hands back a plan by calling a final `submit_plan` tool. Code checks
   the plan against a Pydantic schema and a set of rules (every meal covered, enough
   portions, how long food may wait in the fridge, cooking time, foods I avoid). It
   corrects small slips itself, such as grams of something sold by the piece, and any
   other problems go back to the agent to fix. A local model is asked for the week
   [in steps](docs/decisions/0014-planning-in-steps.md) instead: the dishes, what is eaten
   when, and one recipe at a time.
3. The model picks the meals and leaves the arithmetic to ordinary code, which calculates
   prices, totals and the per-store shopping list from the offer data. The same plan always
   gives the same numbers, and they can be tested.
4. The plan arrives by email once a week. A small web page is used for setup: stores,
   membership, preferences and pantry.

### Design choices

| Choice | Why |
|---|---|
| Own agent loop instead of a framework | The tool-calling loop is only about 150 lines, and without a framework I can see how it works and debug it. |
| LLM chooses, code calculates | LLMs are unreliable at arithmetic, and costs calculated in code can be tested. |
| Claude and Ollama behind one interface | A frontier model and a local one can be compared on the same task with the same evals. |
| SQLite | With a single user, a database file is enough and there is no server to run. It is also easy to back up on a Raspberry Pi. |
| FastAPI + Jinja2 + HTMX | Server-rendered pages with a little interactivity and no JavaScript build step. |
| Scheduling with cron, not inside the app | The app stays a simple CLI and web server, and the OS handles timing. |
| The Raspberry Pi fetches new images itself | Nothing outside needs access to my home network, and a version that does not start is rolled back. |

## How it was built

AI coding agents wrote most of the code, which is why most commits have Claude as their
author. I decided what to build and how it should work, and reviewed the pull requests.
Learning to work this way was part of the point.

The agents follow the rules in [CLAUDE.md](CLAUDE.md). Types are checked strictly, and CI runs
lint, types and tests on every pull request. Every design decision has a short
[record](docs/decisions/) that includes the alternatives.

## Getting started

Requires [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/Vidar-Petersson/Gusteau.git
cd Gusteau
uv sync
cp .env.example .env   # then fill in your settings
uv run gusteau --help
```

[Using Gusteau](docs/usage.md) goes on from there: finding your stores, preferences and pantry,
the web page, language models, planning a week, the email and the evals.

Most of it needs a Claude API key or a local model, but this works straight away:

```bash
uv run gusteau season         # Swedish produce in season this month
uv run gusteau eval cases     # the example weeks that the models are compared on
uv run gusteau web            # the web page, on http://127.0.0.1:8000/
```

## Deployment

```mermaid
flowchart LR
    PR[Merge to main] --> T[Tests]
    PR --> B[Build image<br/>amd64 + arm64]
    B --> R[Test install,<br/>update, rollback]
    T --> P[Publish to<br/>ghcr.io]
    R --> P
    P -. fetched weekly .-> U[Raspberry Pi:<br/>update + health check]
    U -->|healthy| N[New version]
    U -->|not healthy| O[Back to the old one]
```

Every merge to `main` that passes the tests becomes a container image for ordinary computers
and Raspberry Pis. My Pi fetches the newest one every week and goes back to the version before
if it does not start. [docs/raspberry-pi.md](docs/raspberry-pi.md) sets it up, and
[decision record 0011](docs/decisions/0011-docker.md) explains the choices.

To try the image on any computer with Docker, with a `.env` (it may be empty) and a `data`
folder next to `compose.yaml`:

```bash
docker compose up -d          # then open http://127.0.0.1:8000/
```

## Documentation

- [Using Gusteau](docs/usage.md): setup and every command
- [Eval results](docs/eval-results.md): how the models did, week by week
- [Raspberry Pi](docs/raspberry-pi.md): running it every week, with automatic updates
- [Development](docs/development.md): Git hooks, tests, CI, the container image and the demo page
- [Decision records](docs/decisions/): why it is built the way it is

## Data and terms

The offer data comes from unofficial endpoints that ICA and Coop use for their own
websites. They need no login, but they are not public APIs and can change without
notice. Gusteau fetches each store once a week and caches the result locally. It is for
personal use only. Fetched data is never committed to this repository or published.

## Roadmap

- [x] **M0** Project skeleton, tooling and CI
- [x] **M1** Fetch weekly offers from ICA and Coop into SQLite
- [x] **M2** Seasonal produce table, pantry and preferences
- [x] **M3** LLM layer: Claude and Ollama with tool calling
- [x] **M4** Weekly planner: recipes and shopping list per store with cost
- [x] **M5** Web page for setup and preferences
- [x] **M6** Weekly email and scheduled run on a Raspberry Pi
- [x] Evals: compare models on example weeks
- [x] Docker and automatic deployment
- [x] Public demo page
- [ ] Later: getting ICA's offers without a click

## Licence

Gusteau is released under the [MIT Licence](LICENSE). The licence covers the code
only, not the store data it fetches. Energy and protein values in the food table come
from the Swedish Food Agency's food database (Livsmedelsverket), used under
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

## Acknowledgements

Inspired by [chef-gaston](https://repos.nchagnet.eu/repos/chef-gaston).
