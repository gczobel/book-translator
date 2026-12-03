"""Seam 1: the CLI. `init --interview` asks a few questions with defaults; `--yes` asks none."""

import sqlite3
from pathlib import Path

import pytest
import yaml

from book_translator import main

FIXTURES = Path(__file__).parent / "fixtures" / "epub"


def init(tmp_path: Path, *extra: str) -> Path:
    workspace = tmp_path / "ws"
    main(["init", str(FIXTURES / "plain.epub"), "--workspace", str(workspace), *extra])
    return workspace


def variety(ws: Path) -> str:
    with sqlite3.connect(ws / "book.sqlite") as db:
        return str(db.execute("select value from settings where key = 'variety'").fetchone()[0])


def answers(monkeypatch: pytest.MonkeyPatch, *given: str) -> list[str]:
    queue = list(given)
    asked: list[str] = []

    def fake_input(prompt: str) -> str:
        asked.append(prompt)
        return queue.pop(0)

    monkeypatch.setattr("builtins.input", fake_input)
    return asked


def test_the_interview_writes_the_answers_as_overrides_and_the_variety(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answers(
        monkeypatch, "rioplatense", "chiripa, pibe", "loan word=nuestra forma", "Formal nobles."
    )

    ws = init(tmp_path, "--interview")

    assert variety(ws) == "rioplatense"
    body = yaml.safe_load((ws / "overrides.yaml").read_text())
    assert body["banned_words"] == ["chiripa", "pibe"]
    assert body["glossary"] == [{"term": "loan word", "rendering": "nuestra forma"}]
    assert body["notes"] == ["Formal nobles."]


def test_every_question_shows_its_default_and_an_empty_answer_takes_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = answers(monkeypatch, "", "", "", "")

    ws = init(tmp_path, "--interview")

    assert variety(ws) == "neutral"
    assert not (ws / "overrides.yaml").exists()
    assert "[neutral]" in asked[0]
    assert len(asked) == 4


def test_a_variety_given_on_the_command_line_is_not_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = answers(monkeypatch, "", "", "")

    ws = init(tmp_path, "--interview", "--variety", "peninsular")

    assert variety(ws) == "peninsular"
    assert len(asked) == 3


def test_yes_asks_nothing_and_takes_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = answers(monkeypatch)

    ws = init(tmp_path, "--yes")

    assert asked == []
    assert variety(ws) == "neutral"


def test_yes_keeps_a_variety_given_on_the_command_line(tmp_path: Path) -> None:
    assert variety(init(tmp_path, "--yes", "--variety", "rioplatense")) == "rioplatense"
