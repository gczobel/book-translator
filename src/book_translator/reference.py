"""A reference the owner supplies: a Spanish text that feeds the book's voice, never its sentences.

ADR 0004 (amended): the text is read once, in the workspace, and only a short description of its
voice reaches the bible. It is never put in front of the drafter, the polisher or the fidelity
check, and it never goes into git.
"""

import json
import shutil
import sqlite3
from pathlib import Path

from book_translator.epub import open_epub

ROLES = ("tone", "series", "glossary-only", "check")
DIRECTORY = "reference"
SETTING = "reference"
SAMPLE_WORDS = {"tone": 3000, "series": 15000, "glossary-only": 15000}  # words read, by role


class ReferenceFileError(Exception):
    pass


def add_reference(
    workspace: Path,
    db: sqlite3.Connection,
    path: Path,
    roles: list[str],
    original: Path | None = None,
) -> None:
    """Copy the reference (and the English original of it, if given) into the workspace."""
    for file in (path, original):
        if file is not None and not file.is_file():
            raise ReferenceFileError(f"cannot read the reference: {file}")
    folder = workspace / DIRECTORY
    folder.mkdir(exist_ok=True)
    for file in (path, original):
        if file is not None:
            shutil.copyfile(file, folder / file.name)
    with db:
        db.execute("create table if not exists stages (stage text primary key, status text)")
        db.execute(
            "insert or replace into settings values (?, ?)",
            (
                SETTING,
                json.dumps(
                    {"file": path.name, "roles": roles, "original": original and original.name}
                ),
            ),
        )
        db.execute("delete from stages where stage = 'tone'")  # a new reference is read again


def stored(db: sqlite3.Connection) -> dict[str, object] | None:
    row = db.execute("select value from settings where key = ?", (SETTING,)).fetchone()
    loaded: dict[str, object] | None = json.loads(row[0]) if row else None
    return loaded


def sample_of(workspace: Path, name: str, role: str = "tone") -> str:
    """The first words of the reference for a role (an EPUB or a plain-text file)."""
    path = workspace / DIRECTORY / name
    if path.suffix.lower() == ".epub":
        source = open_epub(path)
        text = " ".join(
            source.encode_block(b.id).text
            for chapter in source.book().chapters
            for scene in chapter.scenes
            for b in scene.blocks
        )
    else:
        text = path.read_text(encoding="utf-8")
    return " ".join(text.split()[: SAMPLE_WORDS[role]])
