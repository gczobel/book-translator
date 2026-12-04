# AGENTS.md

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues for `gczobel/book-translator` (via `gh`). See `docs/agents/issue-tracker.md`.

### Triage labels

Default vocabulary: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
Read `GLOSSARY.md` before naming any concept in a plan or ticket: the term may already exist (the book bible, the style sheet, the address grid).

### Checks

Run the checks as `.github/workflows/ci.yml` does: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`.
`git push` runs them through `.githooks/pre-push` (switch the hooks on with `git config core.hooksPath .githooks`).
Merge a green pull request with `scripts/merge-when-green PR [ISSUE]`.
A ticket that changes a stage, the run or a backend also needs the real-model smoke run: `docs/agents/real-run-smoke.md`.
Per-book settings and run options (`overrides.yaml`, `--wait`, references, waivers): `docs/reference/book-settings.md`. A run's log: `WS/logs/run.log`.

## Privacy of the test books (MUST)

This repository is public. **MUST NEVER** write the title, author, character names, places, invented
terms, quotations or any other content of a book that is being translated or tested into anything
that is committed or posted: code, tests, docs, ADRs, commit messages, branch names, issues, pull
requests and comments. Always use generic wording and made-up examples ("a test book", "a loan
word", "Ana says to Luis…"). Book-specific decisions and evidence stay in the private workspace
outside the repo. A deny-list check enforces this; see `docs/agents/privacy.md` before opening an
issue or PR.
