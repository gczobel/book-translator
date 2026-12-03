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
