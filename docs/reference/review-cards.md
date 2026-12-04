# Review cards and choices: the contract between the engine and any front end

The engine stops at a review gate (`analysis`, then `tk`) and writes two files in the workspace:
`<gate>-review.yaml` (the cards) and `<gate>-review.html` (an offline page for the same cards).
A front end, such as the translate-book skill's artifact page, only needs these formats.

## Cards (`<gate>-review.yaml`)

```yaml
cards:
  - id: address-1            # unique within the gate
    question: How does Ana address Luis?
    context: Ana to Luis, chapters 1-end
    options: [tú, usted]
    recommended: usted        # always one of the options
    why: Inferred from the relationship and the register of their scenes.
    free_text: false          # true: any non-empty text is also accepted as the choice
    choice: null              # the reader's answer; empty means the recommendation
```

The `tk` gate adds read-only sections (`auto_resolved`) after `cards`.

## Choices (`approve --choices FILE`)

A JSON object of card id to choice. Cards left out take their recommendation. An unknown id, or a
choice outside the options of a card that does not take free text, is refused with the card named.

```json
{"address-1": "tú", "glossary-3": "our rendering"}
```

`book-translator approve WORKSPACE --choices FILE` records them and opens the gate.

## The final review (`final-review`, `finish`)

After a hands-off run, `book-translator final-review WORKSPACE` groups the open QA findings by kind
and asks the model for a verdict on each one. It writes `final-review.yaml`:

```yaml
cards:
  - id: variety                     # the kind of finding
    title: Words outside the chosen Spanish variety
    items:
      - id: "variety:BLOCK:0"       # card id, block, and a counter
        check: variety
        block: BLOCK                # the source block id
        message: "'word' is not neutral Spanish"
        text: the target paragraph as it is now
        verdict: fix                # fix, or fine (a likely false alarm)
        old: the exact span to replace   # empty when fine
        new: the suggested replacement
        why: one short sentence
```

`book-translator finish WORKSPACE --choices FILE` applies a JSON object of item id to answer:

```json
{"variety:BLOCK:0": {"action": "fix", "new": "wording typed by the owner"},
 "names:BLOCK:0":   {"action": "accept", "reason": "the name is replaced on purpose"},
 "glossary:BLOCK:2": {"action": "rule", "note": "Nobles may use a formal register."}}
```

- `accept` waives that kind of finding for the block, with the reason (the model's `why` if none).
- `fix` replaces `old` with `new` (the suggestion when `new` is left out) in the block's text and
  records an edit of stage `review`.
- `rule` adds the note to the book's overrides, as guidance.
- Items not in the file stay open. An unknown id, or a span no longer in the text, is refused with
  the item named, and nothing is changed. QA runs again at the end.
