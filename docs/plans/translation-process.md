# The translation process: modes, rules sheet, references, split between code and skill

Agreed with the owner on 2026-12-03, after the Vorpatril test run showed that the flow had turned
into a constant chat. The test book is paused. Nothing here is built yet.

## Goal

One command takes an EPUB to a clean ePubLibre-style Spanish EPUB. The owner can leave it alone
or take part, and the assistant is never a required part of the loop.

## Two modes

| | A. Involved | C. Hands-off |
|---|---|---|
| Rules sheet | Interview, with a default for every question | Defaults |
| Gates | Stop at each, or chapter by chapter | Accept the recommended answer |
| Output | EPUB + report | EPUB + report |

A mode is a preset of gate policies (`stop`, `accept-recommended`, `collect-in-report`). It is not
a separate code path. Either mode can take an optional reference (below).

## The report

Every ebook comes with one report in two parts:

1. **Decisions taken:** every choice made without a person, and where it came from.
2. **Needs a human:** the few things only a person can settle and no validator can check (for
   example text that is shaped on purpose, like a calligram). A book with this list still ships.

ePubLibre style errors are not in the second part: the assistant fixes them in every mode, and an
export with an unfixable style error still fails. A deliberately shaped text is the one case that
becomes a book-level waiver with a reason.

## The rules sheet

A file per book, written by the code and read by every later step. It holds the Spanish variety,
tú or usted per pair, banned words, key terms, the register of nobles and similar, and the source
of each rule. Today these live by hand in the workspace `CLAUDE.md`. When a rule changes, the
program finds the translated paragraphs the rule touches and redoes only those.

## References (optional input, any mode)

`--reference PATH --role ROLE[,ROLE]`. The roles:

1. **series**: names, terms, tú or usted, register (fills the rules sheet).
2. **tone**: only the voice (fills the voice part of the sheet).
3. **check**: not read for rules; the finished draft is compared against it (this is `evaluate`).
4. **glossary-only**: names and terms only.

Roles can be combined; `series` wins over `tone` where they disagree. A reference may be a Spanish
edition alone (weaker term matching) or Spanish plus the English original (stronger). It stays in
the workspace, never in git. No role lets the reference's sentences into the draft (ADR 0004).
Using an existing translation as the base to revise is a different product and is out of scope.

## Order of work

1. **Rules sheet**, with the interview and its defaults. Then the tone reference, then the series
   reference. Also the card and choices JSON as the single contract between the engine and any
   front end.
2. **Redo only what a new rule touches.**
3. **Gate policies and the two modes**, and the single report.
4. **Chapter by chapter** (hybrid): whole-book analysis first, then drafting one chapter at a time,
   with a review after chapter 1 and then every N chapters or never.
5. **The skill**: thin, no rules. It starts a run, turns the owner's words into a role, publishes
   the cards as an artifact (usable from the phone through remote control), reads the answers back
   and calls the CLI.

In parallel and not blocking: the automatic ePubLibre fix pass, fewer QA false alarms (#181), and
the style package (below).

## Split between code and skill

| Code (the CLI) | Skill |
|---|---|
| Gate policies, roles, rules sheet, redo-what-a-rule-touches | Starting a run, choosing the mode |
| ADR 0004 guarantee, card and choices formats, report | Words to role, and the conversation |
| Every deterministic check, the ePubLibre fix pass | Publishing the cards, reading the answers back |

If the skill ever needs a rule, the rule goes into the code: a rule in a prompt cannot be tested,
and mode C must run without a chat.

## Review page

The engine keeps the card format and the choices file. How cards are shown is a front end:
the artifact flow (phone, remote control) and the offline HTML page on the computer both stay. The
HTML page moves out of the engine, behind the skill.

## Structure changes (optional, no behaviour change)

- A `style/` package for the Spanish and ePubLibre rules (`typography`, `dialogue`, `lexicon`,
  `epl_check`).
- Split `qa.py` into checks, waiver store and runner, when step 2 touches it.

## Not decided or not verified

- How many of the 85 gate cards in the test book were truly ambiguous (guess: under a fifth).
- Cost and time of a full book; only two chapters have been run.
- Whether a confidence score on recommendations is enough to choose which cards stop a run.
