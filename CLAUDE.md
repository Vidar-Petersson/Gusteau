# Notes for AI coding assistants

Gusteau is a personal AI meal planner and a learning/portfolio project. Read README.md
for the architecture and roadmap.

## Conventions
- British English in code, comments and docs.
- Python 3.14, managed with uv. Add dependencies with `uv add`, never by editing the lock file.
- Before committing, `uv run prek run --all-files` (hygiene, ruff, strict pyright) and
  `uv run pytest` must pass. With `uv run prek install` they run automatically on commit/push.
- Keep the LLM out of arithmetic: prices, totals and quantities are computed in code.
- Pass `encoding="utf-8"` whenever a text file is read or written. Windows defaults to
  cp1252, which garbles å, ä and ö.
- Tests must not hit the network. Store adapters are tested against saved fixture responses.
- Never commit fetched offer data, API keys or `.env`.
- Commit messages and PR titles follow Conventional Commits (`feat(offers): ...`).
- Small pull requests, one milestone or less each. Explain design choices in the PR description.
