"""Redo only what a changed override touches.

When `overrides.yaml` changes after the analysis gate, the bible is merged again and only the
scenes that the change reaches are sent back through drafting, TK resolution, fidelity and polish.
Every other scene keeps its text. A change to the variety or the free notes reaches no scene on its
own: it applies to what is drafted from then on.
"""

import re
import sqlite3
from pathlib import Path

from book_translator.bible import Bible
from book_translator.epub import Epub, open_epub
from book_translator.overrides import apply_stored, fingerprint
from book_translator.qa import contains
from book_translator.stages.draft import passages
from book_translator.stages.fidelity import scenes
from book_translator.workspace import SOURCE_NAME

APPLIED = "overrides_applied"
RESET_STAGES = ("draft", "tk_resolution", "tk gate", "fidelity", "polish", "post_polish_fidelity")
PAST_THE_GATE = ("approved", "skipped")


def _mentions(text: str, term: str) -> bool:
    return bool(term) and re.search(rf"\b{re.escape(term)}\b", text, re.IGNORECASE) is not None


def touched_blocks(old: Bible, new: Bible, source: Epub, targets: dict[str, str]) -> set[str]:
    """The source blocks that a change from the `old` bible to the `new` one reaches."""
    texts = {
        b.id: source.encode_block(b.id).text
        for chapter in source.book().chapters
        for scene in chapter.scenes
        for b in scene.blocks
    }
    glossary = {g.term: (g.rendering, tuple(g.banned_variants)) for g in old.glossary}
    changed_terms = [
        g.term
        for g in new.glossary
        if glossary.get(g.term) != (g.rendering, tuple(g.banned_variants))
    ]
    banned = [w for w in new.banned_words if w not in old.banned_words]
    forms = {
        (r.speaker, r.addressee, r.from_chapter, r.to_chapter, r.form) for r in old.address_grid
    }
    pairs = [
        (r.speaker, r.addressee)
        for r in new.address_grid
        if (r.speaker, r.addressee, r.from_chapter, r.to_chapter, r.form) not in forms
    ]
    hit: set[str] = set()
    for block, text in texts.items():
        if any(_mentions(text, term) for term in changed_terms):
            hit.add(block)
        elif any(contains(targets.get(block, ""), word) for word in banned):
            hit.add(block)
        elif any(_mentions(text, a) and _mentions(text, b) for a, b in pairs):
            hit.add(block)
    return hit


def redo_touched(db: sqlite3.Connection, workspace: Path) -> int:
    """Merge a changed overrides file and send the scenes it reaches back. Returns their count."""
    if fingerprint(workspace) == _stored(db):
        return 0
    row = db.execute("select result from bible").fetchone()
    old = Bible.model_validate_json(row[0])
    apply_stored(db)
    new = Bible.model_validate_json(db.execute("select result from bible").fetchone()[0])
    source = open_epub(workspace / SOURCE_NAME)
    targets = {
        str(s): str(t)
        for s, t in db.execute(
            "select source, group_concat(text, char(10)) from targets group by source"
        )
    }
    hit = touched_blocks(old, new, source, targets)
    reached = [scene for scene in scenes(source) if hit & set(scene.ids)]
    if not reached:
        return 0
    first_of_passage = {p.ids[0]: set(p.ids) for p in passages(source)}
    with db:
        for scene in reached:
            ids = set(scene.ids)
            db.executemany("delete from targets where source = ?", [(i,) for i in ids])
            drafted = [first for first, members in first_of_passage.items() if members <= ids]
            db.executemany(
                "delete from drafted_passages where first_block = ?", [(f,) for f in drafted]
            )
            for table in ("reviewed_scenes", "polished_scenes", "rechecked_scenes"):
                if _has(db, table):
                    db.execute(f"delete from {table} where first_block = ?", (scene.ids[0],))
        db.executemany("delete from stages where stage = ?", [(s,) for s in RESET_STAGES])
    return len(reached)


def _stored(db: sqlite3.Connection) -> str | None:
    row = db.execute("select value from settings where key = ?", (APPLIED,)).fetchone()
    return None if row is None else str(row[0])


def _has(db: sqlite3.Connection, table: str) -> bool:
    return db.execute("select 1 from sqlite_master where name = ?", (table,)).fetchone() is not None
