"""Seam 1: the CLI. `run --wait` sleeps through a plan-window pause and carries on."""

import time
from pathlib import Path
from typing import Any

import pytest

from book_translator import cli, main
from book_translator.claude_code_adapter import BackendUnavailableError
from book_translator.llm import LLMRequest, RawAnswer
from test_cli_bible_part2 import EPUB
from test_cli_polish import PolishAdapter


class PausesOnce(PolishAdapter):
    """Raises a pause on its first call, with a reset time, then answers normally."""

    def __init__(self, resume_at: float | None) -> None:
        super().__init__()
        self.resume_at = resume_at
        self.paused = 0

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        if not self.paused:
            self.paused = 1
            raise BackendUnavailableError("window at 60%", resume_at=self.resume_at)
        return super().complete(request, key, attempt)


@pytest.fixture
def slept(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    naps: list[float] = []
    monkeypatch.setattr(cli, "_sleep", naps.append)
    return naps


def start(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    return ws


def go(ws: Path, adapter: Any, *flags: str) -> None:
    main(["run", str(ws), *flags], adapter=adapter)


def test_hands_off_waits_for_the_reset_and_carries_on(
    tmp_path: Path, slept: list[float], capsys: pytest.CaptureFixture[str]
) -> None:
    adapter = PausesOnce(time.time() + 600)

    go(start(tmp_path), adapter, "--review", "none")

    assert sum(slept) >= 600 + 120 - 5  # until the reset, plus the buffer
    assert max(slept) <= 60
    assert "waiting until" in capsys.readouterr().out


def test_without_wait_a_pause_stops_the_run(tmp_path: Path, slept: list[float]) -> None:
    with pytest.raises(SystemExit, match="stopped"):
        go(start(tmp_path), PausesOnce(time.time() + 600), "--review", "none", "--no-wait")

    assert slept == []


def test_with_a_person_in_the_loop_a_pause_stops_the_run_by_default(
    tmp_path: Path, slept: list[float]
) -> None:
    with pytest.raises(SystemExit, match="stopped"):
        go(start(tmp_path), PausesOnce(time.time() + 600))

    assert slept == []


def test_an_unknown_reset_time_stops_the_run_even_when_waiting(
    tmp_path: Path, slept: list[float]
) -> None:
    with pytest.raises(SystemExit, match="stopped"):
        go(start(tmp_path), PausesOnce(None), "--review", "none", "--wait")

    assert slept == []
