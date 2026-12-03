"""Running the checks, storing findings and reporting them."""

import sqlite3
from collections import defaultdict
from pathlib import Path

from book_translator.bible import Bible
from book_translator.chapters import limit as chapter_limit
from book_translator.epub import Epub
from book_translator.qa.base import (
    CHECKS,
    STAGE,
    Finding,
    QAContext,
    QAFailedError,
    create_tables,
    length_band,
    setting,
)
from book_translator.qa.waivers import stored_accepted, target_hash
from book_translator.workspace import DB_NAME


def run_checks(context: QAContext) -> list[Finding]:
    return [f for function in CHECKS.values() for f in function(context)]


def load_context(db: sqlite3.Connection, source: Epub, bible: Bible) -> QAContext:
    targets: dict[str, list[str]] = defaultdict(list)
    for block, text in db.execute("select source, text from targets order by source, position"):
        targets[str(block)].append(str(text))
    sources = {
        b.id: source.encode_block(b.id)
        for chapter in source.book().chapters[: chapter_limit(db)]
        for scene in chapter.scenes
        for b in scene.blocks
    }
    tks = db.execute("select id, block from tks where resolution is null order by rowid")
    unresolved = db.execute(
        "select block, category, reason, old, new from unresolved_findings order by id"
    )
    return QAContext(
        sources=sources,
        targets=dict(targets),
        bible=bible,
        open_tks=[(str(i), str(b)) for i, b in tks],
        unresolved=[(str(b), f"{c}: {r} ({o!r} -> {n!r})") for b, c, r, o, n in unresolved],
        length_band=length_band(db),
        variety=setting(db, "variety"),
    )


def run_qa(db: sqlite3.Connection, source: Epub, bible: Bible) -> list[Finding]:
    """Run every check and store the report, replacing the previous one. The findings returned
    are the open ones: a finding the owner waived, for a block whose text has not changed since,
    is kept apart as accepted."""
    context = load_context(db, source, bible)
    found = run_checks(context)
    with db:
        create_tables(db)
        waived = {
            (str(c), str(b)): (str(h), str(r))
            for c, b, h, r in db.execute(
                "select check_name, block, target_hash, reason from qa_waivers"
            )
        }
        open_, accepted = [], []
        for f in found:
            waiver = waived.get((f.check, f.block))
            if waiver and waiver[0] == target_hash(context.targets.get(f.block, [])):
                accepted.append((f, waiver[1]))
            else:
                open_.append(f)
        db.execute("delete from qa_findings")
        db.execute("delete from qa_accepted")
        db.executemany(
            "insert into qa_findings (check_name, block, message) values (?, ?, ?)",
            [(f.check, f.block, f.message) for f in open_],
        )
        db.executemany(
            "insert into qa_accepted (check_name, block, message, reason) values (?, ?, ?, ?)",
            [(f.check, f.block, f.message, why) for f, why in accepted],
        )
    return open_


def stored_findings(db: sqlite3.Connection) -> list[Finding]:
    tables = {r[0] for r in db.execute("select name from sqlite_master where type = 'table'")}
    if "qa_findings" not in tables:
        return []
    return [
        Finding(str(c), str(b), str(m))
        for c, b, m in db.execute("select check_name, block, message from qa_findings order by id")
    ]


def render(findings: list[Finding], accepted: list[tuple[Finding, str]] | None = None) -> str:
    accepted = accepted or []
    note = f" ({len(accepted)} accepted)" if accepted else ""
    lines = [
        "QA: passed" + note
        if not findings
        else f"QA: {len(findings)} finding(s) block the build" + note
    ]
    lines += [f"  [{f.check}] {f.block}: {f.message}" for f in findings]
    if accepted:
        lines.append("  Accepted by the owner:")
        lines += [
            f"  [{f.check}] {f.block}: {f.message}" + (f" ({why})" if why else "")
            for f, why in accepted
        ]
    return "\n".join(lines)


def require_qa_clean(db: sqlite3.Connection) -> None:
    """The build calls this first: it cannot go ahead unless QA ran and found nothing."""
    row = db.execute("select status from stages where stage = ?", (STAGE,)).fetchone()
    if row is None or row[0] != "done" or stored_findings(db):
        raise QAFailedError("QA has not passed: run `book-translator run` and fix its findings")


def print_report(workspace: Path) -> None:
    """Print the stored QA report, if QA has run. A failed QA does not make `run` itself fail:
    the run did what it was asked, and the failed stage is what stops the build."""
    db = sqlite3.connect(workspace / DB_NAME)
    try:
        has_stages = db.execute("select 1 from sqlite_master where name = 'stages'").fetchone()
        row = (
            db.execute("select status from stages where stage = ?", (STAGE,)).fetchone()
            if has_stages
            else None
        )
        found = stored_findings(db)
        accepted = stored_accepted(db)
    finally:
        db.close()
    if row is None:
        return
    print(render(found, accepted))
