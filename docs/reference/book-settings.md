# Book settings and run options (`overrides.yaml`, references, waiting, waivers)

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
- Editing it later and running again sends back only the scenes the change reaches: a changed
  glossary term (scenes whose source mentions it), a new banned word (scenes whose translation
  holds it) or a changed address form (scenes mentioning both characters). Those scenes go through
  drafting, TK resolution, fidelity and polish again, so the TK gate asks once more. A change to
  the variety or the notes reaches no scene on its own: it applies from the next draft.
- Removing an entry from the file does not remove it from a bible that already holds it.

## Writing the file at `init`

`book-translator init book.epub --interview` asks four questions (variety, banned words, key terms
as `term=rendering`, one register rule), each showing its default, and writes the answers to
`overrides.yaml`. `--yes` takes every default without asking. Address forms are not asked at
`init`, because the characters are unknown until the analysis; its gate asks for them.

## A tone reference

`book-translator run WORKSPACE --reference voice.txt --role tone` reads the first 3,000 words of a
Spanish text (plain text or EPUB) the owner likes, asks the model for a description of its voice in
at most 120 words, and stores that description in the bible (`tone`, with the file it came from).
A description that repeats eight or more words of the reference in a row is refused and retried, so
no sentence of the reference can reach the bible. The reference is copied into the workspace's
`reference/` folder and never leaves it.

## A series reference

`--reference earlier-book.epub --role series` (EPUB or plain text, in Spanish) gives the model the
English names and terms of this book plus the first 15,000 words of the earlier one. It reports
how the earlier book renders each, and which form of address the characters use. A rendering the
sample does not contain is refused. Accepted renderings enter the glossary with origin `series`
and the file as source; address forms enter the grid with a note. The analysis gate shows each with
its source, and your `overrides.yaml` wins over all of it. The earlier book's English original
(stronger matching) is a later ticket.

## Other reference roles

- `--role glossary-only`: like `series` but takes only names and terms; the address grid is left alone.
- `--role check`: after `export`, compares the finished book with the reference (an EPUB) and writes
  `quality-report.md` and `.json`, as `evaluate` does. If the optional embeddings are missing the
  comparison is skipped with a message, and the export is not affected.
- Roles can be combined (repeat `--role`). `series` and `glossary-only` never touch the voice, and
  `tone` never touches names or terms, so they do not collide; where `series` and an owner override
  disagree, the override wins.

## Waiting for the plan window

With `--backend claude-code`, the run pauses when the plan's 5-hour window reaches `--pause-at`.
`--wait` makes it sleep until the window resets (plus two minutes), then carry on by itself; it is
on by default with `--review none` and off otherwise (`--no-wait` stops instead). It sleeps without
holding the workspace lock. If the reset time is unknown, the run stops as before.

## One term, one rendering (hands-off)

With `--review none`, TK cards whose term ends with another card's term ("gadget", "small
gadget", "gadgets") are settled together in one model call: one base rendering, and the form of it
that fits each sentence. A rendering already in the bible comes first. Terms that only share a
modifier ("Harbor Guard", "Gate Guard") stay apart. Each result shows under "Decisions taken".

## A polish the model cannot get right

In a hands-off run (`--review none`), a scene whose polish the model breaks three times (for
example by rewording a locked term) is kept as the draft stage wrote it, and the report lists it
under "needs a human" as `kept-unpolished`. With a person in the loop the run still stops and says why.

## ePubLibre style errors

The pipeline fixes the ePubLibre style errors it knows how to fix (typography, including spacing and
special characters), and an export fails only on what is left. Text that is set a certain way on
purpose, such as a page shaped like a picture, is the one case a person decides. Waive it by code,
with a reason; it then ships and is listed under "needs a human" in the report:

```yaml
epl_waivers:
  - {code: Q2_straight, reason: the page is shaped like a tree}
```

## Chapter by chapter

`run --until-chapter N` takes chapters 1..N through drafting, TK resolution, fidelity, polish,
typography and QA. The whole-book analysis (names, glossary, address grid) still runs first and
covers every chapter. Run again with a larger N to continue: scenes already done keep their text,
and the TK gate asks again for the new chapters. `status` shows the limit, and `export` waits until
every chapter is translated. Put your answers in `overrides.yaml` after chapter 1 and they apply to
the chapters that follow. `--review none` skips the stops.

With `--reference-original english-original.epub` next to a `series` reference, the model receives
both texts and matches each term across them; a term that does not appear in the English original
is dropped. Without it, the Spanish edition alone still gives a weaker pre-fill.
