"""The series reference: read an earlier book of the series in Spanish and pre-fill the bible.

The model is given the English names and terms of the book being translated and a sample of the
earlier Spanish book, and reports how that book renders them and which form of address the
characters use. Only short renderings and address forms go into the bible, each with its source.
A rendering the sample does not contain is refused, so nothing is invented.
"""

import json
import sqlite3
from typing import Literal

from pydantic import BaseModel, ValidationInfo, field_validator

from book_translator.bible import AddressRule, Bible, GlossaryEntry
from book_translator.llm import LLM, LLMRequest
from book_translator.qa import contains

PROMPT_VERSION = "series-v2"
_PROMPT = (
    "The sample is an earlier book of the same series, in Spanish. For each listed English term "
    "or name that the sample renders, give the exact Spanish rendering it uses. Then list the "
    "form of address (tú or usted) the listed characters use with each other, where the sample "
    "shows it. Skip anything the sample does not show. Do not quote sentences. When the input has "
    "an English original and a Spanish edition, match each term across the two texts."
)


class FoundTerm(BaseModel):
    term: str
    rendering: str


class FoundAddress(BaseModel):
    speaker: str
    addressee: str
    form: Literal["tú", "usted"]


class Found(BaseModel):
    terms: list[FoundTerm] = []
    address: list[FoundAddress] = []


def series_schema(sample: str, terms: set[str], cast: set[str], original: str = "") -> type[Found]:
    class Checked(Found):
        @field_validator("terms")
        @classmethod
        def _only_what_the_sample_shows(cls, value: list[FoundTerm]) -> list[FoundTerm]:
            known = [t for t in value if t.term in terms | cast]
            if original:  # with the English original, each pair must be visible in both texts
                unseen = [t.term for t in known if not contains(original, t.term)]
                known = [t for t in known if t.term not in unseen]
            missing = [t.rendering for t in known if not contains(sample, t.rendering)]
            if missing:
                raise ValueError(f"not found in the sample: {missing}")
            return known

        @field_validator("address")
        @classmethod
        def _known_characters(
            cls, value: list[FoundAddress], info: ValidationInfo
        ) -> list[FoundAddress]:
            return [a for a in value if {a.speaker, a.addressee} <= cast]

    return Checked


def read_series(
    db: sqlite3.Connection,
    llm: LLM,
    model: str,
    name: str,
    sample: str,
    *,
    address: bool = True,
    original: str = "",
) -> None:
    """`address=False` is the glossary-only role: names and terms, never the address grid."""
    bible = Bible.model_validate_json(db.execute("select result from bible").fetchone()[0])
    terms = {g.term for g in bible.glossary}
    cast = {m.name for m in bible.cast}
    request = LLMRequest(
        stage="series",
        prompt_version=PROMPT_VERSION,
        model=model,
        prompt=_PROMPT,
        bible_slice=json.dumps({"terms": sorted(terms), "characters": sorted(cast)}),
        source_text=sample
        if not original
        else json.dumps({"english_original": original, "spanish_edition": sample}),
    )
    found = llm.call(request, series_schema(sample, terms, cast, original)).output
    glossary = {g.term: g for g in bible.glossary}
    for t in found.terms:
        old = glossary.get(t.term)
        glossary[t.term] = GlossaryEntry(
            term=t.term,
            rendering=t.rendering,
            banned_variants=[b for b in (old.banned_variants if old else []) if b != t.rendering],
            context_rule=old.context_rule if old else "",
            origin="series",
            source=name,
            note=f"From the series reference {name}.",
        )
    grid = list(bible.address_grid)
    for a in found.address if address else []:
        same = [r for r in grid if (r.speaker, r.addressee) == (a.speaker, a.addressee)]
        at = grid.index(same[0]) if same else len(grid)
        grid = [r for r in grid if r not in same]
        grid.insert(
            at,
            AddressRule(
                speaker=a.speaker,
                addressee=a.addressee,
                form=a.form,
                note=f"From the series reference {name}.",
            ),
        )
    merged = bible.model_copy(update={"glossary": list(glossary.values()), "address_grid": grid})
    with db:
        db.execute("delete from bible")
        db.execute("insert into bible values (?)", (merged.model_dump_json(),))
