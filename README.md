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

<!-- Add a picture here: a plan on the web page or the weekly email, e.g. docs/week.png -->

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
[full report](docs/eval-results.md) has every week, and [Comparing models](#comparing-models)
shows how to run the evals.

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

### Finding your stores

Gusteau needs one id per store, set in `.env`:

- ICA: open your store's offers page on ica.se. The address ends in the store id,
  `https://www.ica.se/erbjudanden/{store id}/`. Put it in `GUSTEAU_ICA_STORE_ID`.
- Coop: open the store's page on coop.se and follow the link to its digital flyer,
  `https://dr.coop.se/butik/{ledger}`. Put the number in `GUSTEAU_COOP_LEDGER`.

Then, once a week:

```bash
uv run gusteau offers fetch                   # download and save Coop's offers
uv run gusteau offers import ica <saved.html> # save ICA's offers from your browser
uv run gusteau offers show                    # list the offers valid today
uv run gusteau season                         # Swedish produce in season this month
```

ica.se blocks scripts, so Gusteau cannot download ICA's page itself. Instead, open the
offers page in your browser, save it (Ctrl+S, "Webpage, HTML only" is enough) and import
the file. The [web page](#web-page) makes this one click with a bookmarklet.
[Decision record 0002](docs/decisions/0002-ica-offers-from-the-browser.md) explains the
choice.

Gusteau keeps the raw input in `data/raw/`. If a store changes its format,
`uv run gusteau offers parse ica data/raw/ica-<store>.html` re-runs the parser on the
saved file without using the network.

### Preferences and pantry

```bash
uv run gusteau prefs edit                     # opens your preferences as YAML in $EDITOR
uv run gusteau prefs show
uv run gusteau pantry add ris olivolja "krossade tomater"
uv run gusteau pantry remove ris              # when something runs out
uv run gusteau pantry list
```

A comment in the YAML explains each preference. If you save an invalid value, the file
reopens with the error at the top.

### Web page

```bash
uv run gusteau web                   # then open http://127.0.0.1:8000/
```

The web page shows saved plans, edits the same preferences and pantry as the commands
above, fetches Coop's offers, and imports ICA's. In the shop you can tick off a plan's
shopping list line by line, on a phone on the same network if you start the page with
`--host`.

For ICA, drag the *Send to Gusteau* link on the Offers page to your bookmarks bar, open your
store's offers page on ica.se and click the bookmark. The offers open in Gusteau in a new
tab. Uploading a saved page works too.

The page works without JavaScript; with it, small parts of a page update in place. There is
no login, so it listens on this computer only. `--host 0.0.0.0` makes it reachable from your
network, and then anyone on that network can change your data.

### Language models

Gusteau uses Claude by default, which needs credentials from the
[Claude Console](https://platform.claude.com/). The API has no free tier, so buy some
credits there first (the minimum is $5). Then create an API key and put it in `.env`:

```bash
ANTHROPIC_API_KEY=sk-ant-...
```

A key works everywhere, including a Raspberry Pi that runs unattended. On your own
computer, signing in with Anthropic's CLI (`ant auth login`) works too, with no key to
copy.

Check the setup with a small task that needs a tool call:

```bash
uv run gusteau llm demo     # asks for a seasonal dinner and prints each step and its cost
uv run gusteau llm usage    # calls, tokens, time and cost per model
```

The default model is Claude Haiku 5.5, which costs a fraction of a cent per call. Set
`GUSTEAU_CLAUDE_MODEL` to try another, such as `claude-sonnet-5-6`.

To use a local model instead, install [Ollama](https://ollama.com) (0.31.2 or later), pull
a model that can call tools and point Gusteau at it:

```bash
ollama pull qwen3.5:4b
uv run gusteau llm demo --backend ollama
```

`qwen3.5:4b` (about 4 GB) runs on a laptop without a graphics card, slowly; `qwen3.5:9b`
(6.6 GB) is better but slower still. Set `GUSTEAU_LLM_BACKEND=ollama` to make the local
model the default, `GUSTEAU_OLLAMA_MODEL` to choose another one, and `GUSTEAU_OLLAMA_HOST`
if Ollama runs on another computer on your network. A Raspberry Pi is too small for a
useful local model, so it uses Claude.

Neither model could plan a week in one answer, so a local model plans it
[in steps](docs/decisions/0014-planning-in-steps.md): first the dishes, then what is eaten
when, then one recipe at a time. `qwen3.5:9b` manages that in about half an hour. To choose
the way yourself, for any model, set `GUSTEAU_PLAN_STYLE` to `whole` or `steps`, or use
`--style`.

### Planning a week

With the week's offers fetched and a model set up:

```bash
uv run gusteau plan new              # plan the coming week and print it as Markdown
uv run gusteau plan new > week.md    # progress goes to the terminal, the plan to the file
uv run gusteau plan show             # the latest plan again (or `plan show 3`)
```

A plan starts on the next batch-cooking day in the preferences (choose another with
`--start 2026-12-20`), and the offers must be valid on that day, since that is when you
shop. It has the week at a glance, what to cook on which day and what to freeze, a
shopping list per store, and the recipes. Offers are costed exactly from their package
sizes and deals. Things that are not on offer are listed without a price, because
Gusteau does not know regular prices yet. A plan with Claude Haiku 5.5 should cost
around a cent; `gusteau llm usage` shows what each call cost.

### Email

Gusteau sends the plan from a mail account of its own. With Gmail: make a new account for
Gusteau, turn on two-step verification, create an app password (Google Account, Security,
App passwords) and put it in `.env`:

```bash
GUSTEAU_SMTP_USER=gusteau.example@gmail.com
GUSTEAU_SMTP_PASSWORD=abcd efgh ijkl mnop     # the app password, not the account's own
GUSTEAU_MAIL_TO=you@example.com
```

```bash
uv run gusteau plan email                    # mail the latest plan
uv run gusteau plan email 3 --to a@b.se      # another plan, another address
uv run gusteau plan email --save week.eml    # write the mail to a file instead, to check it
```

The mail is the whole plan in HTML (week, cooking, shopping list, recipes), with the
same plan as plain text for mail programs that do not show HTML.

### The weekly run

```bash
uv run gusteau weekly            # fetch Coop's offers, plan the week, mail it
uv run gusteau weekly --force    # plan again even if this week already has a plan
```

`gusteau weekly` is what the scheduler starts, on the morning of the first batch-cooking day
(Sunday by default). The week starts on that day, which is also the shopping day, and
is planned from Coop's offers plus any ICA offers you have imported that are still valid.
If the week already has a plan, Gusteau mails that one and does not make another. A failed
run waits an hour and tries once more; if that fails too, you get a mail saying what went
wrong.

To run it every week on a Raspberry Pi, together with the web page, see
[Deployment](#deployment).

### Comparing models

The evals run the planner on six made-up weeks and compare how well different models do:

```bash
uv run gusteau eval cases                            # the example weeks
uv run gusteau eval run                              # each week 3 times with the default model
uv run gusteau eval run --model claude-sonnet-5-6    # the same with another model
uv run gusteau eval run --backend ollama --model qwen3.5:9b --repeats 1 --case march-one-store
uv run gusteau eval grade                            # score 20 plans yourself, blind
uv run gusteau eval judge                            # Claude Opus scores every accepted plan
uv run gusteau eval report > report.md               # the comparison as Markdown tables
```

`eval run` and `eval judge` call real models and cost money. Once they have spent
`--max-usd` (5 dollars unless you say otherwise) they make no more calls, and a plan or
review that is not finished then is dropped. Run them again to carry on. A model whose
price is not in `src/gusteau/llm/pricing.py` is not run, since the limit could not be kept.

Code measures how often a plan is accepted, what the week costs, its energy and protein,
and how varied it is. The judge scores the rest, and your own scores show how far to trust
it. Decision records [0008](docs/decisions/0008-evals.md) and
[0010](docs/decisions/0010-judge.md) explain the choices and their limits.

The detailed results from December 2026, with three plans per week. The local models only
planned `march-one-store`, once per row, so don't compare their energy and food cost with the
averages of the others:

| Model | Accepted | Cut off | Seconds | API cost per plan | kcal/person/day | Food, kr/1,000 kcal |
| --- | --- | --- | --- | --- | --- | --- |
| Claude Haiku 5.5 | 18/18 | 0 | 76 ± 8 | $0.010 | 1753 ± 65 | 41 ± 2 |
| Claude Haiku 5.5, before the changes | 13/18 | 5 | 67 ± 6 | $0.008 | 1562 ± 101 | 42 ± 3 |
| Claude Sonnet 5.6 | 18/18 | 0 | 48 ± 2 | $0.081 | 2082 ± 45 | 35 ± 1 |
| qwen3.5:4b (Ollama) | 0/1 | 0 | 2056 | - | - | - |
| qwen3.5:9b (Ollama) | 0/1 | 0 | 7227 | - | - | - |
| qwen3.5:9b (Ollama), in steps | 1/1 | 0 | 1661 | - | 2361 | 50 |

- Five of Haiku's first answers, most of them thinking, were longer than the planner's limit
  of 16,000 tokens. With 32,000 every plan was accepted, though often not at the first
  attempt. Sonnet's were all accepted at the first attempt.
- Haiku plans too little food unless code checks it. In the two weeks with an energy goal it
  first reached about two thirds of it. Now code adds up the energy and
  [sends such a week back](docs/decisions/0009-energy-goal.md), and the plans reach about
  nine tenths. Sonnet lands about a tenth above the goal without help. In the weeks without a
  goal nothing is checked, and in three of those four Haiku still plans less than Sonnet.
- Sonnet costs about eight times as much, which for one plan a week is about 4 dollars a year.
- The local models ran on a laptop without a graphics card. `qwen3.5:4b` did not manage a plan
  in the right format in five attempts. `qwen3.5:9b` did in four of five, but every plan broke
  at least nine rules, mostly by planning two dishes for the same meal, and sending the
  problems back did not help. It took two hours.
- Asked for the same week [in steps](docs/decisions/0014-planning-in-steps.md), `qwen3.5:9b`
  had a plan accepted in 28 minutes. It reached 98 % of the energy goal, and only one recipe
  had to be written again. The food cost about 117 kr a day, against 88 for Haiku and 86 for
  Sonnet in that week. It is a single plan, so it shows that the model can do it, not how
  often.

The food table behind the energy figures is rough, so don't read anything into small
differences here either. The [full report](docs/eval-results.md) has every week.

## Development

Install the Git hooks once per clone:

```bash
uv sync
uv run prek install
```

[prek](https://github.com/j178/prek) is a fast drop-in for
[pre-commit](https://pre-commit.com), written in Rust, and reads the same
`.pre-commit-config.yaml`. You can also install it globally with `uv tool install prek`.

After `prek install`, every `git commit` runs file hygiene checks, ruff (lint and format)
and pyright on the files you commit, and checks that the message follows
[Conventional Commits](https://www.conventionalcommits.org) (`feat: ...`,
`fix(offers): ...`). Every `git push` also runs the tests. When a hook fixes a file (ruff
formatting, say), the commit stops so you can review the change, `git add` it and commit
again.

The tools can also be run by hand:

```bash
uv run prek run --all-files   # every hook on every file
uv run pytest                 # tests
uv run ruff check .           # lint
uv run ruff format .          # format
uv run pyright                # type check (strict)
```

CI runs the same hooks and the tests on every pull request, so a commit that passed the
hooks locally should pass there as well. Pull requests are squash-merged and a PR's title
becomes its commit message on `main`, so CI also checks that the title follows
Conventional Commits. Ruff and pyright run through `uv run`, which means the hooks, CI and
your editor all use the versions pinned in `uv.lock`.

The tests never use the network. Store adapters are tested against the synthetic examples
in `tests/fixtures/`, and the agent code against a scripted `FakeModel`. A few tests call
real models; they are skipped unless you ask for them, and never run in CI:

```bash
GUSTEAU_LIVE_TESTS=1 uv run pytest -m live            # both Claude and Ollama
GUSTEAU_LIVE_TESTS=1 uv run pytest -m live -k ollama  # only the local model
GUSTEAU_LIVE_TESTS=1 uv run pytest -m live -k "planned and claude" -s  # plan a test week
```

Design decisions are recorded in [`docs/decisions/`](docs/decisions/).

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

To build and test it from the source instead:

```bash
docker build -t gusteau:test .
GUSTEAU_IMAGE=gusteau:test docker compose up -d
tests/docker/update.sh gusteau:test      # install, update and roll back in a temporary folder
```

### The demo page

The [demo page](https://vidar-petersson.github.io/Gusteau/) is the folder `site/`, published
by GitHub Pages when it changes on `main`. It is plain HTML with no build step; to see a
change, run `uv run python -m http.server --directory site 8080` and open
http://127.0.0.1:8080/.
[Decision record 0012](docs/decisions/0012-demo-page.md) explains the choices.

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
