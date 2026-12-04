---
name: translate-book
description: Translate an English EPUB into Spanish with the book-translator CLI, either hands-off or with the owner choosing at each review gate, in a computer or remote-control (phone) session. Use when the user asks to translate a book or to continue a translation workspace.
---

# Translate a book

Drive the `book-translator` CLI. Keep every rule in the CLI and the workspace files; this skill only
starts commands and carries the owner's answers. Run commands from the repository root with
`uv run book-translator`.

## 1. Choose the mode

Ask once, with these two options and a recommendation:
- **Involved**: the owner decides at the review gates (default when the owner wants a say).
- **Hands-off**: no questions; `run --review none` takes every recommendation and the book ships
  with a report. Use it when the owner says to translate and deliver.

Done when the mode is known.

## 2. Set up the workspace

1. `init BOOK.epub --workspace WS --variety V` (ask for the variety when it is not given:
   peninsular, rioplatense or neutral, default neutral). Add `--yes` for hands-off.
2. For involved mode, ask the owner for banned words, key terms (`term=rendering`) and a register
   rule, and write them to `WS/overrides.yaml` (format: `docs/reference/book-settings.md`).
3. If the owner gives a reference text, pass it on `run`: `--reference FILE --role ROLE`, where ROLE
   is one of `tone`, `series`, `glossary-only`, `check`. Map the owner's words to the closest role,
   say which one you picked, and ask when none fits. A reference never supplies sentences.

Done when `WS/book.sqlite` exists and the overrides file holds the owner's answers.

## 3. Run, and carry the gates

1. `run WS` (add `--review none` for hands-off, `--until-chapter N` to go chapter by chapter). A
   hands-off run waits out a plan-window pause and carries on by itself; follow it in
   `WS/logs/run.log`.
2. When the run stops at a gate, read `WS/<gate>-review.yaml` (contract:
   `docs/reference/review-cards.md`) and publish the cards as an artifact page: one card per screen
   with its question, context, options and recommendation, and a button that shows the choices as
   JSON to copy. Follow the `artifact-design` skill. The owner works from the page, on a computer or
   a phone.
3. The owner sends the JSON back in the chat. Save it to a file, then
   `approve WS --choices FILE`, then `run WS` again.
4. Repeat until `status WS` says nothing is left to run.

Done when `status` reports no waiting gate and the QA stage has run.

## 4. Export and report

1. `export WS`. An ePubLibre style error fails the export with the list of what to fix; fix it in
   the text or the stage that wrote it and export again, without asking the owner.
2. Read `WS/report.md` and tell the owner in plain words: what was decided automatically, what
   needs a person, and where the EPUB is.

3. When "Needs a human" has items, offer the final review: `final-review WS`, then publish
   `WS/final-review.yaml` as an artifact page (one card per kind, each finding with its text, the
   model's verdict and suggested fix, and the buttons accept, fix with a typed answer, and rule),
   with the answers saved where you can read them without a copy and paste. Write the answers to a
   JSON file, run `finish WS --choices FILE`, then `export WS` again. Contract:
   `docs/reference/review-cards.md`.

Done when the EPUB exists and the report is summarised. Only the owner may decide the items under
"Needs a human".

## Privacy

The book being translated is private. Keep its title, names and text out of commits, issues and
pull requests; see `docs/agents/privacy.md`.
