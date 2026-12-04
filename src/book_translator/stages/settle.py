"""Hands-off: TK cards for the same term are settled together, in one call per term.

Each recurring-term TK would otherwise be settled alone by its own recommendation, so one source
term could end up with several renderings. Cards whose term ends with another card's term
("gadget", "small gadget"; "gadget", "gadgets") form a group; a modifier alone does not join two
terms ("Harbor Guard", "Gate Guard"). The model gives one base rendering for the group and
the form of it that fits each card's sentence. A rendering the bible already holds for the term
comes first.
"""

import json
import re
import sqlite3
from collections import defaultdict

from pydantic import BaseModel, Field, model_validator

from book_translator.bible import Bible
from book_translator.llm import LLM, LLMRequest
from book_translator.renderings import has_note
from book_translator.stages.context import bible_slice

PROMPT_VERSION = "tk-group-v1"
_PROMPT = (
    "These TK cards are all the same recurring term in different sentences. Decide it once: give "
    "the base rendering of the term, then for each card the form of that rendering that fits its "
    "sentence (article, number, gender). If the bible has a rendering for the term, use it. "
    "Every card must use the same word for the term. Give only target-language text, never a note."
)


class Choice(BaseModel):
    id: str
    resolution: str = Field(min_length=1)


class Settled(BaseModel):
    base: str = Field(min_length=1)
    choices: list[Choice]


def group_schema(ids: list[str], excerpts: dict[str, str]) -> type[Settled]:
    """The answer's schema for one group: one choice per card, each plain text for its sentence."""

    class Group(Settled):
        @model_validator(mode="after")
        def _every_card_answered(self) -> "Group":
            if sorted(c.id for c in self.choices) != sorted(ids):
                raise ValueError(f"give exactly one choice for each of {ids}")
            for c in self.choices:
                if has_note(c.resolution, excerpts[c.id]):
                    raise ValueError(f"{c.id}: give text for the sentence, not a note")
            return self

    return Group


def _words(span: str) -> tuple[str, ...]:
    """A term as comparable words: lower case, punctuation off, a plural 's' dropped."""
    words = re.findall(r"[a-z’']+", span.lower().replace("’", "'"))
    return tuple(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


def groups(rows: list[tuple[str, str]]) -> list[list[str]]:
    """Ids of the cards that share a term, from (id, span) pairs; only groups of two or more."""
    terms = {id_: _words(span) for id_, span in rows}
    found: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for id_, words in terms.items():
        if not words:
            continue
        ends = [t for t in terms.values() if t and words[-len(t) :] == t]
        found[min(ends, key=len)].append(id_)
    return [ids for ids in found.values() if len(ids) > 1]


def settle(
    db: sqlite3.Connection, llm: LLM, bible: Bible, model: str, escalated: set[str]
) -> dict[str, str]:
    """The choice for each card of a group, by id. Cards alone or unanswered are left out."""
    db.row_factory = sqlite3.Row
    try:
        rows = db.execute(
            "select id, span, excerpt, candidates, recommendation from tks"
            " where type = 'new recurring term' and resolution is null order by rowid"
        ).fetchall()
    finally:
        db.row_factory = None
    rows = [r for r in rows if r["id"] in escalated]
    by_id = {r["id"]: r for r in rows}
    chosen: dict[str, str] = {}
    for ids in groups([(r["id"], r["span"]) for r in rows]):
        cards = [
            {
                "id": i,
                "term": by_id[i]["span"],
                "sentence": by_id[i]["excerpt"],
                "candidates": [c["rendering"] for c in json.loads(by_id[i]["candidates"])],
                "recommendation": by_id[i]["recommendation"],
            }
            for i in ids
        ]
        shown = " ".join(f"{c['term']} {c['sentence']}" for c in cards)

        request = LLMRequest(
            stage="tk_group",
            prompt_version=PROMPT_VERSION,
            model=model,
            prompt=_PROMPT,
            bible_slice=bible_slice(bible, shown, 0, []),
            source_text=json.dumps({"cards": cards}),
        )
        chosen |= {
            c.id: c.resolution
            for c in llm.call(
                request, group_schema(ids, {i: by_id[i]["excerpt"] for i in ids})
            ).output.choices
        }
    return chosen
