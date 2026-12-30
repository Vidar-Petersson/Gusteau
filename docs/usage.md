# Using Gusteau

How to set Gusteau up and use it, from the store ids to the weekly email. Install it first, as
the [README](../README.md#getting-started) describes. To run it every week on a Raspberry Pi,
follow [the guide for that](raspberry-pi.md) as well.

## Finding your stores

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
[Decision record 0002](decisions/0002-ica-offers-from-the-browser.md) explains the
choice.

Gusteau keeps the raw input in `data/raw/`. If a store changes its format,
`uv run gusteau offers parse ica data/raw/ica-<store>.html` re-runs the parser on the
saved file without using the network.

## Preferences and pantry

```bash
uv run gusteau prefs edit                     # opens your preferences as YAML in $EDITOR
uv run gusteau prefs show
uv run gusteau pantry add ris olivolja "krossade tomater"
uv run gusteau pantry remove ris              # when something runs out
uv run gusteau pantry list
```

A comment in the YAML explains each preference. If you save an invalid value, the file
reopens with the error at the top.

## Web page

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

## Language models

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
[in steps](decisions/0014-planning-in-steps.md): first the dishes, then what is eaten
when, then one recipe at a time. `qwen3.5:9b` manages that in about half an hour. To choose
the way yourself, for any model, set `GUSTEAU_PLAN_STYLE` to `whole` or `steps`, or use
`--style`.

## Planning a week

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

## Email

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

## The weekly run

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
[the guide](raspberry-pi.md).

## Comparing models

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
it. Decision records [0008](decisions/0008-evals.md) and
[0010](decisions/0010-judge.md) explain the choices and their limits.

The results so far are in [the eval results](eval-results.md).
