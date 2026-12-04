"""Shared types, text helpers and the check registry of the QA stage."""

import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from book_translator.bible import Bible
from book_translator.inline import EncodedBlock

STAGE = "qa"


DEFAULT_LENGTH_BAND = (0.5, 2.0)


class QAFailedError(Exception):
    pass


@dataclass(frozen=True)
class Finding:
    check: str
    block: str
    message: str


@dataclass(frozen=True)
class QAContext:
    """What the checks look at. Block ids are the source blocks'; targets are in order."""

    sources: dict[str, EncodedBlock]
    targets: dict[str, list[str]]
    bible: Bible
    open_tks: list[tuple[str, str]] = field(default_factory=list)  # (TK id, block)
    unresolved: list[tuple[str, str]] = field(default_factory=list)  # (block, reason)
    length_band: tuple[float, float] = DEFAULT_LENGTH_BAND
    variety: str = ""  # the workspace setting; empty when unset


_CODES = re.compile(r'<pc id="\d+">|</pc>|<ph id="\d+"/>')


def plain(text: str) -> str:
    """The text without its inline codes."""
    return _CODES.sub("", text)


def source_text(context: QAContext, block: str) -> str:
    return plain(context.sources[block].text)


def target_text(context: QAContext, block: str) -> str:
    return " ".join(plain(t) for t in context.targets.get(block, []))


def contains(text: str, phrase: str) -> bool:
    """Whole-word, case-insensitive containment (never of an empty phrase)."""
    return (
        bool(phrase)
        and re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE) is not None
    )


_ARTICLE = re.compile(r"^(?:el|la|los|las)\s+", re.IGNORECASE)


_NOTE = re.compile(r"\s*\([^)]*\)")


def renderings(rendering: str) -> list[str]:
    """The wordings a bible rendering allows: `a / b` is either one, a note in brackets is not
    part of the wording, and a leading article may change or go (`el X` in `al X`, `del X`)."""
    found = []
    for alternative in rendering.split(" / "):
        wording = _NOTE.sub("", alternative).strip()
        if not wording:
            continue
        found.append(wording)
        bare = _ARTICLE.sub("", wording)
        if bare != wording and bare:
            found.append(bare)
    return found


def rendered(text: str, rendering: str) -> bool:
    """Whether `text` carries `rendering`, in any of the wordings it allows."""
    return any(contains(text, wording) for wording in renderings(rendering))


def occurrences(text: str, phrase: str) -> int:
    """How many times `phrase` stands in `text`, as whole words, ignoring case."""
    if not phrase:
        return 0
    return len(re.findall(rf"(?<!\w){re.escape(phrase)}(?!\w)", text, re.IGNORECASE))


def rendered_count(text: str, rendering: str) -> int:
    """How many times `text` carries `rendering`, in any of the wordings it allows. A wording
    that is part of a longer one (`X` in `el X`) is not counted twice."""
    wordings = sorted(renderings(rendering), key=len, reverse=True)
    if not wordings:
        return 0
    pattern = "|".join(re.escape(w) for w in wordings)
    return len(re.findall(rf"(?<!\w)(?:{pattern})(?!\w)", text, re.IGNORECASE))


Check = Callable[[QAContext], list[Finding]]


CHECKS: dict[str, Check] = {}


def check(name: str) -> Callable[[Check], Check]:
    def register(function: Check) -> Check:
        CHECKS[name] = function
        return function

    return register


def setting(db: sqlite3.Connection, key: str) -> str:
    row = db.execute("select value from settings where key = ?", (key,)).fetchone()
    return "" if row is None else str(row[0])


def length_band(db: sqlite3.Connection) -> tuple[float, float]:
    row = db.execute("select value from settings where key = 'qa_length_band'").fetchone()
    if row is None:
        return DEFAULT_LENGTH_BAND
    low, high = str(row[0]).split(",")
    return float(low), float(high)


def create_tables(db: sqlite3.Connection) -> None:
    db.execute(
        "create table if not exists qa_findings (id integer primary key autoincrement,"
        " check_name text not null, block text not null, message text not null)"
    )
    db.execute(
        "create table if not exists qa_accepted (id integer primary key autoincrement,"
        " check_name text not null, block text not null, message text not null,"
        " reason text not null default '')"
    )
    db.execute(
        "create table if not exists qa_waivers (check_name text not null, block text not null,"
        " target_hash text not null, reason text not null default '',"
        " primary key (check_name, block))"
    )
