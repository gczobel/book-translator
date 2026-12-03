# Existing translations never feed the draft

No stage reads the text of an existing translation of the book being translated. Doing so
would copy another translator's work, and for test books it would contaminate the comparison
with the reference translation. Two narrow exceptions are allowed, and both are switched off
for evaluation runs:

- **Established terminology**: S1's web research may take terms a published series already
  uses in the target language (names, invented words). They come from wikis or earlier
  volumes, never from the book's own translated text. Each is stored as a glossary entry
  marked "established", with its source.
- **Reference translations**: used only after the build, by the scoring step (alignment, chrF,
  LLM judge, optional COMET).

A sister-language translation as evidence for the address grid is a possible later
extension (issue #3). It would only feed the analysis, never the drafter.

## Amendment (2026-12-03): a reference the user supplies

The user may supply a reference for the book being translated: an earlier book of the same series
(in Spanish, optionally with its English original) or a tone example. It may feed the book's rules
sheet only: names, terms, tú or usted, register and voice. It never feeds the sentences of the
draft, and every rule taken from it is recorded with its source. It stays in the workspace and
never in git. See `docs/plans/translation-process.md`. Evaluation runs switch this off, as above.
