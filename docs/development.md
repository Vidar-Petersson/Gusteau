# Development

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

Design decisions are recorded in [`docs/decisions/`](decisions/).

## The container image

To build the image from the source and test it:

```bash
docker build -t gusteau:test .
GUSTEAU_IMAGE=gusteau:test docker compose up -d
tests/docker/update.sh gusteau:test      # install, update and roll back in a temporary folder
```

## The demo page

The [demo page](https://vidar-petersson.github.io/Gusteau/) is the folder `site/`, published
by GitHub Pages when it changes on `main`. It is plain HTML with no build step; to see a
change, run `uv run python -m http.server --directory site 8080` and open
http://127.0.0.1:8080/.
[Decision record 0012](decisions/0012-demo-page.md) explains the choices.
