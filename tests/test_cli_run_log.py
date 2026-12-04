"""Seam 1: the CLI. `run` keeps a log in the workspace, whatever the terminal shows."""

import re
from pathlib import Path

import pytest

from book_translator import main
from test_cli_bible_part2 import EPUB
from test_cli_polish import PolishAdapter


def run_log(ws: Path) -> str:
    return (ws / "logs" / "run.log").read_text()


def started(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    return ws


def test_a_run_writes_its_progress_lines_with_a_time_to_the_workspace_log(tmp_path: Path) -> None:
    ws = started(tmp_path)

    main(["run", str(ws), "--review", "none"], adapter=PolishAdapter())

    lines = run_log(ws).splitlines()
    assert any("[draft] start" in line for line in lines)
    assert all(re.match(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d ", line) for line in lines)


def test_a_quiet_run_still_writes_the_log(tmp_path: Path) -> None:
    ws = started(tmp_path)

    main(["run", str(ws), "--review", "none", "--quiet"], adapter=PolishAdapter())

    assert "[draft] start" in run_log(ws)


def test_a_second_run_adds_to_the_log(tmp_path: Path) -> None:
    ws = started(tmp_path)
    main(["run", str(ws), "--review", "none"], adapter=PolishAdapter())
    first = run_log(ws)

    main(["run", str(ws), "--review", "none"], adapter=PolishAdapter())

    assert run_log(ws).startswith(first)
    assert len(run_log(ws)) > len(first)


def test_the_message_that_stopped_a_run_is_in_the_log(tmp_path: Path) -> None:
    ws = started(tmp_path)

    with pytest.raises(SystemExit):
        main(["run", str(ws), "--cap", "0.0001"], adapter=PolishAdapter())

    assert "stopped" in run_log(ws)
