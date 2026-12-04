"""Seam 1: the CLI. Every export writes one report: decisions taken, and what needs a human."""

from pathlib import Path

import pytest

from book_translator import main
from test_cli_draft import source_ids
from test_cli_export import fake_epubcheck
from test_cli_qa import CountingAdapter, set_target, tamper, translate


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    return translate(tmp_path, CountingAdapter())


def exported(ws: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    fake_epubcheck(tmp_path, monkeypatch)
    set_target(ws, source_ids()[1], "Era una tarde tranquila.")
    main(["run", str(ws)], adapter=CountingAdapter())
    main(["export", str(ws)])
    return (ws / "report.md").read_text(encoding="utf-8")


def test_a_clean_book_gets_a_report_that_says_so(
    ws: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    report = exported(ws, tmp_path, monkeypatch)

    assert "## Decisions taken" in report
    assert "## Needs a human" in report
    assert "Nothing needs a person." in report


def test_the_report_lists_automatic_gate_choices_and_unresolved_edits(
    ws: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tamper(ws, "insert or replace into settings values ('review', 'none')")
    tamper(ws, "create table if not exists automatic_gates (gate text primary key)")
    tamper(ws, "insert into automatic_gates values ('analysis')")
    tamper(ws, "insert into decisions values ('analysis', 'dialogue-test', 'raya-split')")
    tamper(
        ws,
        "insert into unresolved_findings (stage, block, position, old, new, reason, category)"
        " values ('fidelity', ?, 0, 'a', 'b', 'a pun that cannot be kept', 'wordplay')",
        source_ids()[1],
    )

    report = exported(ws, tmp_path, monkeypatch)

    assert "**analysis gate**: accepted the recommended answers" in report
    assert "dialogue-test: raya-split" in report
    assert "a pun that cannot be kept" in report
    assert "Nothing needs a person." not in report
    assert "report.md" in capsys.readouterr().out


def test_a_hands_off_book_ships_with_its_open_qa_findings_in_the_list(
    ws: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tamper(ws, "insert or replace into settings values ('review', 'none')")
    fake_epubcheck(tmp_path, monkeypatch)
    set_target(ws, source_ids()[1], "x" * 400)
    main(["run", str(ws)], adapter=CountingAdapter())

    main(["export", str(ws)])

    report = (ws / "report.md").read_text(encoding="utf-8")
    assert "QA finding" in report
    assert "Nothing needs a person." not in report
    assert (ws / "ws.es.epub").is_file()


def test_an_ePubLibre_error_the_owner_waived_ships_and_is_listed_with_its_reason(
    ws: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from book_translator import export as export_module
    from book_translator.style.epl_check import EplFinding

    fake_epubcheck(tmp_path, monkeypatch)
    bad = EplFinding("Q2_straight", "error", "OEBPS/ch1.xhtml p3", "straight quote")
    monkeypatch.setattr(export_module, "check_epub", lambda _path: [bad])
    (ws / "overrides.yaml").write_text(
        "epl_waivers:\n  - {code: Q2_straight, reason: the page is shaped like a tree}\n",
        encoding="utf-8",
    )
    set_target(ws, source_ids()[1], "Era una tarde tranquila.")
    main(["run", str(ws)], adapter=CountingAdapter())

    main(["export", str(ws)])

    report = (ws / "report.md").read_text(encoding="utf-8")
    assert "Q2_straight" in report and "shaped like a tree" in report
    assert (ws / "ws.es.epub").is_file()
