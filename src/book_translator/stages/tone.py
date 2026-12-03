"""The tone reference: describe the voice of a Spanish text the owner likes, in the owner's bible.

Only the description reaches the bible. The description may not repeat the reference: no run of
eight words may be copied from it, so no sentence of the reference can travel on (ADR 0004).
"""

import re
import sqlite3

from pydantic import BaseModel, field_validator

from book_translator.bible import Bible, Tone
from book_translator.llm import LLM, LLMRequest

PROMPT_VERSION = "tone-v1"
COPIED_RUN = 8  # words in a row that mark a copied sentence
_PROMPT = (
    "Describe the voice of this Spanish text in at most 120 words, so that another writer can "
    "match it: register, sentence length and rhythm, how dialogue sounds, how close the narrator "
    "stands, what to avoid. Describe; do not quote or paraphrase any sentence of the text."
)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def copied_run(description: str, reference: str) -> bool:
    """True if the description repeats COPIED_RUN or more words of the reference in a row."""
    ref, mine = _words(reference), _words(description)
    runs = {tuple(ref[i : i + COPIED_RUN]) for i in range(len(ref) - COPIED_RUN + 1)}
    return any(tuple(mine[i : i + COPIED_RUN]) in runs for i in range(len(mine) - COPIED_RUN + 1))


def tone_schema(reference: str) -> type[BaseModel]:
    class ToneDescription(BaseModel):
        description: str

        @field_validator("description")
        @classmethod
        def _own_words(cls, value: str) -> str:
            if copied_run(value, reference):
                raise ValueError("it repeats a sentence of the reference; describe it instead")
            return value

    return ToneDescription


def describe(db: sqlite3.Connection, llm: LLM, model: str, name: str, sample: str) -> None:
    request = LLMRequest(
        stage="tone",
        prompt_version=PROMPT_VERSION,
        model=model,
        prompt=_PROMPT,
        bible_slice="",
        source_text=sample,
    )
    result = llm.call(request, tone_schema(sample)).output
    bible = Bible.model_validate_json(db.execute("select result from bible").fetchone()[0])
    bible = bible.model_copy(update={"tone": Tone(description=result.description, source=name)})  # type: ignore[attr-defined]
    with db:
        db.execute("delete from bible")
        db.execute("insert into bible values (?)", (bible.model_dump_json(),))
