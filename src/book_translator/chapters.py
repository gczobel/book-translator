"""Run chapter by chapter: `run --until-chapter N` takes the book's chapters 1..N through the
stages that write the translation. The whole-book analysis always comes first and covers every
chapter, so the glossary and the address grid are already settled when chapter 1 is drafted."""

import sqlite3
from pathlib import Path

SETTING = "until_chapter"
RESET_STAGES = ("draft", "tk_resolution", "tk gate", "fidelity", "polish", "post_polish_fidelity")


def limit(db: sqlite3.Connection) -> int | None:
    """The last chapter to translate (1-based), or None for the whole book."""
    row = db.execute("select value from settings where key = ?", (SETTING,)).fetchone()
    return int(row[0]) if row else None


def set_limit(database: Path, chapter: int) -> None:
    """Remember the limit. Raising it sends the translating stages back to work on the new
    chapters; the scenes already done keep their text because each stage tracks them itself."""
    db = sqlite3.connect(database)
    try:
        with db:
            db.execute("create table if not exists stages (stage text primary key, status text)")
            old = limit(db)
            db.execute("insert or replace into settings values (?, ?)", (SETTING, str(chapter)))
            if old is not None and chapter > old:
                db.executemany("delete from stages where stage = ?", [(s,) for s in RESET_STAGES])
    finally:
        db.close()
