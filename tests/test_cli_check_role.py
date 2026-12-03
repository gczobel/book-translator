"""Seam 1: the CLI. The check role compares the finished book with a reference translation."""

import json
from pathlib import Path

import pytest

from book_translator import main
from test_cli_draft import source_ids
from test_cli_evaluate import FakeEmbedder, make_epub
from test_cli_export import fake_epubcheck
from test_cli_qa import CountingAdapter, set_target, translate


def test_export_with_a_check_reference_writes_the_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_epubcheck(tmp_path, monkeypatch)
    ws = translate(tmp_path, CountingAdapter())
    set_target(ws, source_ids()[1], "Era una tarde tranquila.")
    main(["run", str(ws)], adapter=CountingAdapter())
    reference = make_epub(tmp_path / "ref.epub", [("Uno", ["Era una tarde tranquila."])])
    main(
        ["run", str(ws), "--reference", str(reference), "--role", "check"],
        adapter=CountingAdapter(),
    )

    main(["export", str(ws)], embedder=FakeEmbedder())

    out = capsys.readouterr().out
    assert "Comparison with the reference" in out
    assert json.loads((ws / "quality-report.json").read_text())


def test_without_a_check_reference_export_compares_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_epubcheck(tmp_path, monkeypatch)
    ws = translate(tmp_path, CountingAdapter())
    set_target(ws, source_ids()[1], "Era una tarde tranquila.")
    main(["run", str(ws)], adapter=CountingAdapter())

    main(["export", str(ws)], embedder=FakeEmbedder())

    assert "Comparison with the reference" not in capsys.readouterr().out
    assert not (ws / "quality-report.json").exists()
