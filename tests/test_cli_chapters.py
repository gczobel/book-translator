"""Seam 1: the CLI. `run --until-chapter N` translates a book chapter by chapter."""

import sqlite3
from pathlib import Path

import pytest

from book_translator import main
from test_cli_bible_part2 import EPUB
from test_cli_draft import source_ids
from test_cli_export import fake_epubcheck
from test_cli_qa import CountingAdapter


def translated(ws: Path) -> set[str]:
    with sqlite3.connect(ws / "book.sqlite") as db:
        return {str(r[0]) for r in db.execute("select distinct source from targets")}


def advance(ws: Path, adapter: CountingAdapter, until: int) -> None:
    main(["run", str(ws), "--until-chapter", str(until)], adapter=adapter)
    for _ in range(2):  # the analysis gate (first time only) and the TK gate
        try:
            main(["approve", str(ws)])
        except SystemExit:
            break
        main(["run", str(ws)], adapter=adapter)


def test_chapters_are_translated_in_steps_and_earlier_text_is_not_redone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_epubcheck(tmp_path, monkeypatch)
    ws = tmp_path / "ws"
    adapter = CountingAdapter()
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    ids = source_ids()
    first = {i for i in ids if "ch1.xhtml" in i}
    second = {i for i in ids if "ch2.xhtml" in i}
    assert first and second

    advance(ws, adapter, 1)
    assert translated(ws) == first
    drafts_after_one = adapter.stages.count("draft")
    with pytest.raises(SystemExit):
        main(["export", str(ws)])

    advance(ws, adapter, 2)
    assert translated(ws) == first | second
    assert 0 < adapter.stages.count("draft") - drafts_after_one < len(ids)
    main(["export", str(ws)])
    assert (ws / "ws.es.epub").is_file()


def test_status_says_how_far_the_translation_has_gone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    ws = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    main(["run", str(ws), "--until-chapter", "1"], adapter=CountingAdapter())
    capsys.readouterr()

    main(["status", str(ws)])

    assert "Translating chapters 1-1 of 2" in capsys.readouterr().out
