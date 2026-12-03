"""The owner's per-book decisions, kept in `overrides.yaml` and merged into the book bible.

The owner writes a decision once (variety, address form, banned words, glossary renderings, free
notes); every stage reads the bible, so every stage follows it. The overrides win over the
analysis and over the reader's gate choices, and merging twice changes nothing.
"""

import sqlite3
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from book_translator.bible import AddressRule, Bible, GlossaryEntry

OVERRIDES_NAME = "overrides.yaml"
Form = Literal["tú", "usted"]


class OverridesError(Exception):
    pass


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a misspelt key is an error, not silently ignored


class AddressOverride(_Strict):
    speaker: str
    addressee: str
    form: Form
    from_chapter: int | None = None
    to_chapter: int | None = None


class GlossaryOverride(_Strict):
    term: str
    rendering: str
    banned: list[str] = []


class Overrides(_Strict):
    variety: Literal["peninsular", "rioplatense", "neutral"] | None = None
    address: list[AddressOverride] = []
    banned_words: list[str] = []
    glossary: list[GlossaryOverride] = []
    notes: list[str] = []


def load_overrides(workspace: Path) -> Overrides:
    """The workspace's overrides; none when the file is absent."""
    path = workspace / OVERRIDES_NAME
    if not path.is_file():
        return Overrides()
    try:
        return Overrides.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    except (yaml.YAMLError, ValidationError) as exc:
        raise OverridesError(f"{path.name}: {exc}") from exc


def _unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def apply_overrides(bible: Bible, overrides: Overrides) -> tuple[Bible, list[str]]:
    """The bible with the overrides merged in, and what each one replaced."""
    changes: list[str] = []
    grid = list(bible.address_grid)
    for o in overrides.address:
        same = [
            r
            for r in grid
            if (r.speaker, r.addressee, r.from_chapter, r.to_chapter)
            == (o.speaker, o.addressee, o.from_chapter, o.to_chapter)
        ]
        if not same:
            same = [r for r in grid if (r.speaker, r.addressee) == (o.speaker, o.addressee)]
        suggested = same[0].form if same else None
        note = (
            f"Set by the owner; the analysis suggested {suggested}."
            if suggested and suggested != o.form
            else "Set by the owner."
        )
        replacement = AddressRule(**o.model_dump(), note=note)
        at = grid.index(same[0]) if same else len(grid)  # keep the rule where it was
        grid = [r for r in grid if r not in same]
        grid.insert(at, replacement)
        if suggested and suggested != o.form:
            changes.append(f"{o.speaker} to {o.addressee}: {o.form} (analysis: {suggested})")
    glossary = list(bible.glossary)
    for g in overrides.glossary:
        old = next((e for e in glossary if e.term == g.term), None)
        banned = _unique([*(old.banned_variants if old else []), *g.banned])
        entry = GlossaryEntry(
            term=g.term,
            rendering=g.rendering,
            banned_variants=[b for b in banned if b != g.rendering],
            origin="owner",
            note=(
                f"Set by the owner; the analysis suggested {old.rendering}."
                if old and old.rendering != g.rendering
                else "Set by the owner."
            ),
        )
        if old and old.rendering != g.rendering:
            changes.append(f"{g.term}: {g.rendering} (analysis: {old.rendering})")
        at = glossary.index(old) if old else len(glossary)
        glossary = [e for e in glossary if e.term != g.term]
        glossary.insert(at, entry)
    merged = bible.model_copy(
        update={
            "address_grid": grid,
            "glossary": glossary,
            "banned_words": _unique([*bible.banned_words, *overrides.banned_words]),
            "owner_notes": _unique([*bible.owner_notes, *overrides.notes]),
        }
    )
    try:
        return Bible.model_validate(merged.model_dump()), changes
    except ValidationError as exc:
        raise OverridesError(f"{OVERRIDES_NAME}: {exc.errors()[0]['msg']}") from exc


def apply_stored(db: sqlite3.Connection) -> None:
    """Merge the workspace's overrides into the stored bible and its variety setting."""
    workspace = Path(db.execute("pragma database_list").fetchone()[2]).parent
    overrides = load_overrides(workspace)
    row = db.execute("select result from bible").fetchone()
    if row is None:
        return
    merged, _ = apply_overrides(Bible.model_validate_json(row[0]), overrides)
    with db:
        db.execute("delete from bible")
        db.execute("insert into bible values (?)", (merged.model_dump_json(),))
        if overrides.variety:
            db.execute(
                "insert or replace into settings values ('variety', ?)", (overrides.variety,)
            )
