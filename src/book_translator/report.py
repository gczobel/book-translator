"""The one report that ships with every book: what was decided without a person, and what needs one.

ePubLibre style errors are never listed here: they fail the export and the pipeline fixes them.
A book that has a "needs a human" list still ships.
"""

import sqlite3
from pathlib import Path

from book_translator.style.epl_check import EplFinding
from book_translator.workspace import DB_NAME

REPORT_NAME = "report.md"


def _rows(db: sqlite3.Connection, sql: str) -> list[tuple[object, ...]]:
    try:
        return db.execute(sql).fetchall()
    except sqlite3.OperationalError:  # the table does not exist in this workspace yet
        return []


def _decisions(db: sqlite3.Connection) -> list[str]:
    lines: list[str] = []
    for (gate,) in _rows(db, "select gate from automatic_gates order by gate"):
        lines.append(f"- **{gate} gate**: accepted the recommended answers without a person.")
        for id_, choice in _rows(db, f"select id, choice from decisions where gate = '{gate}'"):
            lines.append(f"  - {id_}: {choice}")
    for id_, span, resolution in _rows(
        db,
        "select id, span, resolution from tks"
        " where resolver is not null and resolver != 'human' order by rowid",
    ):
        lines.append(f"- **{id_}** ({span}): resolved automatically as: {resolution}")
    for check, block, reason in _rows(
        db, "select check_name, block, reason from qa_accepted order by id"
    ):
        lines.append(f"- QA finding accepted ({check}, {block}): {reason or 'no reason given'}")
    return lines


def _needs_a_human(db: sqlite3.Connection, waived: list[tuple[EplFinding, str]]) -> list[str]:
    lines = [
        f"- QA finding {check} in {block}: {message}"
        for check, block, message in _rows(
            db, "select check_name, block, message from qa_findings order by id"
        )
    ]
    lines += [
        f"- **{stage}**, {block}: {reason} ({category})"
        for stage, block, reason, category in _rows(
            db, "select stage, block, reason, category from unresolved_findings order by id"
        )
    ]
    lines += [
        f"- ePubLibre {f.code} in {f.where} waived by the owner: {reason}" for f, reason in waived
    ]
    return lines


def _style_notes(style: list[EplFinding]) -> list[str]:
    return [f"- {f.code} in {f.where}: {f.message}" for f in style if f.severity == "warning"]


def build_report(
    workspace: Path, style: list[EplFinding], waived: list[tuple[EplFinding, str]] | None = None
) -> str:
    db = sqlite3.connect(workspace / DB_NAME)
    try:
        decided = _decisions(db)
        needed = _needs_a_human(db, waived or [])
    finally:
        db.close()
    return "\n".join(
        [
            "# Translation report",
            "",
            "## Decisions taken",
            "",
            *(
                decided
                or ["Everything was settled by a person; nothing was decided automatically."]
            ),
            "",
            "## Needs a human",
            "",
            *(needed or ["Nothing needs a person."]),
            "",
            "## ePubLibre notes",
            "",
            "Warnings only; errors would have failed the export.",
            "",
            *(_style_notes(style) or ["None."]),
            "",
        ]
    )
