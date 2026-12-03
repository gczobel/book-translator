# Owner overrides (`overrides.yaml`)

A per-book file in the workspace, next to `book.sqlite`. It holds the owner's decisions once, and
every stage follows them, because they are merged into the stored book bible before the analysis
gate and again after the reader's gate choices (the owner has the last word). A misspelt key stops
the run with its name.

```yaml
variety: neutral            # peninsular | rioplatense | neutral
address:                    # who says tú or usted to whom (names as in the cast)
  - {speaker: Ana, addressee: Luis, form: tú}
  - {speaker: Luis, addressee: Ana, form: tú, from_chapter: 3}
banned_words: [a-word-never-to-use]
glossary:
  - {term: loan word, rendering: our rendering, banned: [a rendering to avoid]}
notes:
  - Nobles speak a more formal register.
```

- Where an override replaces what the analysis suggested, the gate card says so.
- `banned_words` are a QA finding wherever they appear, and polish and fidelity may not bring them in.
- `notes` travel with the bible into the draft, polish and fidelity prompts.
- The file is merged into the bible before the analysis gate and again when the gate is approved.
  Editing it after that has no effect yet: re-applying a changed override and redoing only the
  affected paragraphs is the separate "redo only what a changed override touches" ticket.
- Removing an entry from the file does not remove it from a bible that already holds it.

## Writing the file at `init`

`book-translator init book.epub --interview` asks four questions (variety, banned words, key terms
as `term=rendering`, one register rule), each showing its default, and writes the answers to
`overrides.yaml`. `--yes` takes every default without asking. Address forms are not asked at
`init`, because the characters are unknown until the analysis; its gate asks for them.
