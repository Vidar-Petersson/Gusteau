# Gusteau

An AI meal planner that builds a week of meals around what is on offer at my local
supermarkets. Each week it reads the current offers from my local ICA and Coop
stores, asks an LLM agent to plan lunchboxes for the school week and the rest of
the week's meals, and emails me the recipes and a shopping list split by store, with
an estimated cost.

It is also a learning project: a small, end-to-end AI application with tool-using
agents, switchable LLM backends (Claude and a local model via Ollama), evaluations,
and deployment to a Raspberry Pi.

> **Status:** early development. See [Roadmap](#roadmap).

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

1. **Offers.** One adapter per store turns that chain's offer data into a common
   `Offer` model, which is cached in SQLite.
2. **Planning.** An LLM agent gets tools for reading offers, the seasonal table and
   my pantry, and hands back a plan through a final `submit_plan` tool. The plan is
   validated against a Pydantic schema; invalid plans are sent back for correction.
3. **Costing.** The model chooses meals; plain code does the arithmetic. Prices,
   totals and the per-store shopping list are computed deterministically from the
   offer data, so the numbers can be trusted and tested.
4. **Delivery.** The plan is emailed once a week. A small web page handles setup
   (stores, membership, preferences, pantry).

### Design choices

| Choice | Why |
|---|---|
| Own agent loop instead of a framework | The tool-calling loop is only ~150 lines. Writing it makes the mechanics visible and easy to debug. |
| LLM chooses, code calculates | LLMs are unreliable at arithmetic. Keeping costs in code makes them testable. |
| Claude and Ollama behind one interface | Compare a frontier model with a local one on the same task and the same evals. |
| SQLite | One user, one file, nothing to run. Easy to back up on a Raspberry Pi. |
| FastAPI + Jinja2 + HTMX | Server-rendered pages with a little interactivity and no JavaScript build step. |
| Scheduling with cron, not inside the app | The app stays a simple CLI and web server; the OS handles timing. |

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

- **ICA:** open your store's offers page on ica.se. Its address ends in the store id,
  `https://www.ica.se/erbjudanden/{store id}/`. Put it in `GUSTEAU_ICA_STORE_ID`.
- **Coop:** open the store's page on coop.se and follow the link to its digital flyer,
  `https://dr.coop.se/butik/{ledger}`. Put the number in `GUSTEAU_COOP_LEDGER`.

Then, once a week:

```bash
uv run gusteau offers fetch                   # download and save Coop's offers
uv run gusteau offers import ica <saved.html> # save ICA's offers from your browser
uv run gusteau offers show                    # list the offers valid today
uv run gusteau season                         # Swedish produce in season this month
```

### Preferences and pantry

```bash
uv run gusteau prefs edit                     # opens your preferences as YAML in $EDITOR
uv run gusteau prefs show
uv run gusteau pantry add ris olivolja "krossade tomater"
uv run gusteau pantry remove ris              # when something runs out
uv run gusteau pantry list
```

Each preference is explained by a comment in the YAML. Invalid values are caught when
you save, and the file reopens with the error at the top.

ica.se blocks scripts, so Gusteau does not download ICA's page itself: open the offers
page in your browser, save it (Ctrl+S, "Webpage, HTML only" is enough) and import the
file. A one-click bookmarklet will replace this step once the web page (M5) exists.
[Decision record 0002](docs/decisions/0002-ica-offers-from-the-browser.md) explains why.

If a store changes its format, the raw input is kept in `data/raw/`, and
`uv run gusteau offers parse ica data/raw/ica-<store>.html` re-runs the parser on it
without using the network.

## Development

Install the Git hooks once per clone:

```bash
uv sync
uv run prek install
```

[prek](https://github.com/j178/prek) is a fast, Rust-based drop-in for
[pre-commit](https://pre-commit.com) and reads the same `.pre-commit-config.yaml`.
After `prek install`, every `git commit` runs file hygiene checks, ruff (lint + format)
and pyright on what you commit and checks that the message follows
[Conventional Commits](https://www.conventionalcommits.org) (`feat: ...`, `fix(offers): ...`);
every `git push` also runs the tests. If a hook
fixes a file (ruff formatting, say), the commit stops so you can review the change,
`git add` it and commit again. Prefer a global install? `uv tool install prek` works too.

The tools can also be run by hand:

```bash
uv run prek run --all-files   # every hook on every file
uv run pytest                 # tests
uv run ruff check .           # lint
uv run ruff format .          # format
uv run pyright                # type check (strict)
```

Pull requests are squash-merged, so a PR's title becomes its commit on `main`; CI checks
that titles follow Conventional Commits too. CI runs the same hooks and the tests on every pull request, so a commit that passed the
hooks locally should pass CI too. Ruff and pyright run through `uv run`, so hooks, CI and
your editor all use the versions pinned in `uv.lock`.

Tests never use the network: store adapters are tested against the synthetic examples
in `tests/fixtures/`.

Design decisions are recorded in [`docs/decisions/`](docs/decisions/).

## Data and terms

The offer data comes from unofficial endpoints that ICA and Coop use for their own
websites. They need no login, but they are not public APIs and can change without
notice. Gusteau fetches each store once a week, caches the result locally and is for
personal use only. Fetched data is never committed to this repository or published.

## Roadmap

- [x] **M0** Project skeleton, tooling and CI
- [x] **M1** Fetch weekly offers from ICA and Coop into SQLite
- [x] **M2** Seasonal produce table, pantry and preferences
- [ ] **M3** LLM layer: Claude and Ollama with tool calling
- [ ] **M4** Weekly planner: recipes and shopping list per store with cost
- [ ] **M5** Web page for setup and preferences
- [ ] **M6** Weekly email and scheduled run
- [ ] Later: evals, Docker, deployment to a Raspberry Pi

## Licence

Gusteau is released under the [MIT Licence](LICENSE). The licence covers the code
only, not the store data it fetches.

## Acknowledgements

Inspired by [chef-gaston](https://repos.nchagnet.eu/repos/chef-gaston).
