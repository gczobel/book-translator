"""Seam 1: the CLI. `run --review none` never stops at a review gate."""

import sqlite3
from pathlib import Path

import pytest

from book_translator import main
from test_cli_bible_part2 import EPUB
from test_cli_draft import source_ids, tk
from test_cli_resolve import ResolveAdapter
from test_cli_tk_gate import unsure


def escalated() -> ResolveAdapter:
    hard = tk(block=source_ids()[2], provisional="Algo.", scope="recurring", span="nothing")
    return ResolveAdapter([hard], unsure)


def states(ws: Path) -> dict[str, str]:
    with sqlite3.connect(ws / "book.sqlite") as db:
        return dict(db.execute("select stage, status from stages"))


def hands_off(tmp_path: Path, *flags: str) -> Path:
    ws = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    try:
        main(["run", str(ws), *flags], adapter=escalated())
    except Exception:  # the stub adapter cannot answer the later stages; the gates are what count
        pass
    return ws


def test_review_none_passes_both_gates_and_takes_the_recommended_answers(tmp_path: Path) -> None:
    ws = hands_off(tmp_path, "--review", "none")

    got = states(ws)
    assert got["analysis gate"] == "skipped"
    assert got["tk gate"] == "approved"
    with sqlite3.connect(ws / "book.sqlite") as db:
        assert {r[0] for r in db.execute("select gate from automatic_gates")} == {"analysis", "tk"}
        assert db.execute("select count(*) from tks where resolution is null").fetchone() == (0,)
        assert {r[0] for r in db.execute("select resolver from tks")} == {"automatic"}
        assert db.execute("select count(*) from review_cards where gate = 'tk'").fetchone()[0] > 0


@pytest.mark.parametrize("level", ["key", "full"])
def test_the_other_levels_keep_stopping_at_the_gate(tmp_path: Path, level: str) -> None:
    ws = hands_off(tmp_path, "--review", level)

    assert states(ws)["analysis gate"] == "waiting"


def test_no_flag_keeps_stopping_at_the_gate(tmp_path: Path) -> None:
    assert states(hands_off(tmp_path))["analysis gate"] == "waiting"


def test_a_gate_already_waiting_is_accepted_when_the_run_resumes_hands_off(
    tmp_path: Path,
) -> None:
    ws = hands_off(tmp_path)
    assert states(ws)["analysis gate"] == "waiting"

    try:
        main(["run", str(ws), "--review", "none"], adapter=escalated())
    except Exception:
        pass

    assert states(ws)["analysis gate"] == "skipped"
