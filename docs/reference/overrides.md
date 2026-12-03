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
- To change a rule later, edit the file and run again; redoing only the affected paragraphs is
  planned (ticket for "redo only what a changed override touches").
