"""Seam 1: the CLI. The owner's per-book overrides reach the bible, the gate and the checks."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
import yaml

from book_translator import main
from book_translator.bible import Bible
from book_translator.overrides import (
    AddressOverride,
    GlossaryOverride,
    Overrides,
    apply_overrides,
)
from test_cli_bible_part2 import EPUB, PART1, Part2Adapter, part2
from test_cli_gate import GLOSSARY, REVIEW, adapter, bible, cards


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(path), "--variety", "neutral"])
    return path


def write_overrides(ws: Path, **body: Any) -> None:
    (ws / "overrides.yaml").write_text(yaml.safe_dump(body, allow_unicode=True), encoding="utf-8")


def test_an_address_override_replaces_the_analysis_and_the_gate_says_so(ws: Path) -> None:
    write_overrides(ws, address=[{"speaker": "Hiram", "addressee": "Sir Simon", "form": "tú"}])

    main(["run", str(ws)], adapter=adapter())

    grid = [r for r in bible(ws)["address_grid"] if r["speaker"] == "Hiram"]
    assert [r["form"] for r in grid] == ["tú"]
    card = next(c for c in cards(ws) if c["id"] == "address-1")
    assert card["recommended"] == "tú"
    assert "owner" in card["why"].lower() and "usted" in card["why"]


def test_glossary_banned_words_and_notes_reach_the_bible(ws: Path) -> None:
    write_overrides(
        ws,
        variety="rioplatense",
        glossary=[{"term": "ghost", "rendering": "espectro", "banned": ["fantasma"]}],
        banned_words=["chiripa"],
        notes=["Nobles speak a more formal register."],
    )

    main(["run", str(ws)], adapter=Part2Adapter([json.dumps(part2(glossary=GLOSSARY))]))

    stored = bible(ws)
    entry = next(g for g in stored["glossary"] if g["term"] == "ghost")
    assert (entry["rendering"], entry["origin"], entry["banned_variants"]) == (
        "espectro",
        "owner",
        ["fantasma"],
    )
    assert stored["banned_words"] == ["chiripa"]
    assert stored["owner_notes"] == ["Nobles speak a more formal register."]
    with sqlite3.connect(ws / "book.sqlite") as db:
        assert db.execute("select value from settings where key = 'variety'").fetchone() == (
            "rioplatense",
        )


def test_an_override_survives_the_readers_gate_choices(ws: Path) -> None:
    write_overrides(ws, address=[{"speaker": "Hiram", "addressee": "Sir Simon", "form": "tú"}])
    main(["run", str(ws)], adapter=adapter())
    document = yaml.safe_load((ws / REVIEW).read_text())
    next(c for c in document["cards"] if c["id"] == "address-1")["choice"] = "usted"
    (ws / REVIEW).write_text(yaml.safe_dump(document, allow_unicode=True, sort_keys=False))

    main(["approve", str(ws)])

    grid = [r for r in bible(ws)["address_grid"] if r["speaker"] == "Hiram"]
    assert [r["form"] for r in grid] == ["tú"]


def test_an_override_for_a_character_outside_the_cast_stops_the_run_with_the_name(
    ws: Path,
) -> None:
    write_overrides(ws, address=[{"speaker": "Nobody", "addressee": "Hiram", "form": "tú"}])

    with pytest.raises(SystemExit) as stop:
        main(["run", str(ws)], adapter=adapter())

    assert "Nobody" in str(stop.value)


def test_a_misspelt_key_is_refused_not_ignored(ws: Path) -> None:
    write_overrides(ws, banned_word=["chiripa"])

    with pytest.raises(SystemExit) as stop:
        main(["run", str(ws)], adapter=adapter())

    assert "banned_word" in str(stop.value)


def test_applying_twice_changes_nothing() -> None:
    base = Bible.model_validate_json(json.dumps({**PART1, **part2(glossary=GLOSSARY)}))
    overrides = Overrides(
        banned_words=["x"],
        notes=["n"],
        address=[AddressOverride(speaker="Hiram", addressee="Sir Simon", form="tú")],
        glossary=[GlossaryOverride(term="ghost", rendering="espectro", banned=["fantasma"])],
    )

    once = apply_overrides(base, overrides)
    twice = apply_overrides(once, overrides)

    assert once == twice


def test_an_owner_banned_word_is_a_qa_finding_anywhere_in_the_translation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from test_cli_draft import source_ids
    from test_cli_qa import CountingAdapter, findings, qa, set_target, tamper, translate

    adapter = CountingAdapter()
    ws = translate(tmp_path, adapter)
    block = source_ids()[1]
    row = sqlite3.connect(ws / "book.sqlite").execute("select result from bible").fetchone()
    stored = json.loads(row[0])
    stored["banned_words"] = ["chiripa"]
    tamper(ws, "update bible set result = ?", json.dumps(stored))
    set_target(ws, block, "Fue pura chiripa que llegara.")

    qa(ws, adapter, capsys)

    assert (block, "banned_word") in findings(ws)


def test_an_override_with_a_chapter_range_leaves_the_pairs_other_ranges_alone() -> None:
    base = Bible.model_validate_json(json.dumps({**PART1, **part2()}))
    override = AddressOverride(
        speaker="Sir Simon", addressee="Hiram", form="usted", from_chapter=1, to_chapter=1
    )

    merged = apply_overrides(base, Overrides(address=[override]))

    ranges = [
        (r.from_chapter, r.to_chapter, r.form)
        for r in merged.address_grid
        if r.speaker == "Sir Simon"
    ]
    assert (3, None, "usted") in ranges and (1, 2, "tú") in ranges and (1, 1, "usted") in ranges


def test_polish_and_fidelity_may_not_bring_in_an_owner_banned_word_even_capitalised() -> None:
    from book_translator.stages.fidelity import check_rewrite

    bible = Bible.model_validate_json(json.dumps({**PART1, **part2()}))
    bible = apply_overrides(bible, Overrides(banned_words=["chiripa"]))

    with pytest.raises(ValueError, match="banned"):
        check_rewrite("Fue suerte.", "Chiripa, fue.", bible, "block 1")
    check_rewrite("Fue una chiripada.", "Fue una chiripada.", bible, "block 1")


def test_approving_with_a_bad_overrides_file_is_a_message_not_a_traceback(ws: Path) -> None:
    main(["run", str(ws)], adapter=adapter())
    write_overrides(ws, address=[{"speaker": "Nobody", "addressee": "Hiram", "form": "tú"}])

    with pytest.raises(SystemExit) as stop:
        main(["approve", str(ws)])

    assert "Nobody" in str(stop.value)
