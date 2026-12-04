"""Waivers and accepted findings: findings a person has looked at and waived."""

import hashlib
import sqlite3

from book_translator.qa.base import STAGE, Finding, create_tables, plain


class WaiverError(Exception):
    """A finding cannot be waived (there is no such open finding)."""


def target_hash(texts: list[str]) -> str:
    """What a waiver was given for: the block's target text as it was when it was looked at."""
    return hashlib.sha256(" ".join(plain(t) for t in texts).encode()).hexdigest()


def waive(db: sqlite3.Connection, check_name: str, blocks: list[str], reason: str = "") -> int:
    """Accept the open `check_name` findings of `blocks`, as they stand now. Returns how many
    findings that accepted. A block with no such open finding is an error and changes nothing."""
    create_tables(db)
    missing = [
        b
        for b in blocks
        if not db.execute(
            "select 1 from qa_findings where check_name = ? and block = ?", (check_name, b)
        ).fetchone()
    ]
    if missing:
        raise WaiverError(f"no open {check_name} finding in block(s): {', '.join(missing)}")
    count = 0
    with db:
        for block in blocks:
            texts = [
                str(r[0])
                for r in db.execute(
                    "select text from targets where source = ? order by position", (block,)
                )
            ]
            db.execute(
                "insert or replace into qa_waivers values (?, ?, ?, ?)",
                (check_name, block, target_hash(texts), reason),
            )
            rows = db.execute(
                "select check_name, block, message from qa_findings"
                " where check_name = ? and block = ?",
                (check_name, block),
            ).fetchall()
            db.executemany(
                "insert into qa_accepted (check_name, block, message, reason) values (?, ?, ?, ?)",
                [(*row, reason) for row in rows],
            )
            db.execute(
                "delete from qa_findings where check_name = ? and block = ?", (check_name, block)
            )
            count += len(rows)
        if not db.execute("select 1 from qa_findings").fetchone():
            db.execute("update stages set status = 'done' where stage = ?", (STAGE,))
    return count


def unwaive(db: sqlite3.Connection, check_name: str, blocks: list[str]) -> int:
    """Take back the waiver of `check_name` for `blocks`: its accepted findings are open again
    and QA fails until they are fixed or waived anew. Returns how many findings reopened."""
    create_tables(db)
    missing = [
        b
        for b in blocks
        if not db.execute(
            "select 1 from qa_waivers where check_name = ? and block = ?", (check_name, b)
        ).fetchone()
    ]
    if missing:
        raise WaiverError(f"no waiver for {check_name} in block(s): {', '.join(missing)}")
    count = 0
    with db:
        for block in blocks:
            rows = db.execute(
                "select check_name, block, message from qa_accepted"
                " where check_name = ? and block = ?",
                (check_name, block),
            ).fetchall()
            db.executemany(
                "insert into qa_findings (check_name, block, message) values (?, ?, ?)", rows
            )
            db.execute(
                "delete from qa_accepted where check_name = ? and block = ?", (check_name, block)
            )
            db.execute(
                "delete from qa_waivers where check_name = ? and block = ?", (check_name, block)
            )
            count += len(rows)
        if count:
            db.execute("update stages set status = 'failed' where stage = ?", (STAGE,))
    return count


def stored_accepted(db: sqlite3.Connection) -> list[tuple[Finding, str]]:
    tables = {r[0] for r in db.execute("select name from sqlite_master where type = 'table'")}
    if "qa_accepted" not in tables:
        return []
    return [
        (Finding(str(c), str(b), str(m)), str(r))
        for c, b, m, r in db.execute(
            "select check_name, block, message, reason from qa_accepted order by id"
        )
    ]
