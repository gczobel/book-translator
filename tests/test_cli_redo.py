"""Seam 1: the CLI. A changed override sends back only the scenes it reaches."""

import sqlite3
from pathlib import Path

import pytest
import yaml

from book_translator import main
from test_cli_draft import source_ids
from test_cli_fidelity import query
from test_cli_qa import GLOSSARY, CountingAdapter, translate


def targets(ws: Path) -> dict[str, str]:
    with sqlite3.connect(ws / "book.sqlite") as db:
        return {
            str(s): str(t)
            for s, t in db.execute(
                "select source, group_concat(text, char(10)) from targets group by source"
            )
        }


@pytest.fixture
def booked(tmp_path: Path) -> tuple[Path, CountingAdapter]:
    adapter = CountingAdapter(glossary=GLOSSARY)
    return translate(tmp_path, adapter), adapter


def test_a_changed_glossary_override_redoes_only_the_scenes_that_mention_the_term(
    booked: tuple[Path, CountingAdapter], capsys: pytest.CaptureFixture[str]
) -> None:
    ws, adapter = booked
    before = targets(ws)
    draft_calls = adapter.stages.count("draft")
    (ws / "overrides.yaml").write_text(
        yaml.safe_dump({"glossary": [{"term": "evening", "rendering": "tarde"}]}), encoding="utf-8"
    )

    main(["run", str(ws)], adapter=adapter)

    shown = capsys.readouterr()
    assert "reached by a changed override" in shown.out + shown.err
    assert 0 < adapter.stages.count("draft") - draft_calls < draft_calls
    after = targets(ws)
    untouched = [b for b in before if b != source_ids()[1]]
    assert all(after[b] == before[b] for b in untouched if "evening" not in before[b])


def test_an_unchanged_overrides_file_redoes_nothing(
    booked: tuple[Path, CountingAdapter],
) -> None:
    ws, adapter = booked
    (ws / "overrides.yaml").write_text(yaml.safe_dump({"banned_words": ["zzz"]}), encoding="utf-8")
    main(["run", str(ws)], adapter=adapter)
    calls = len(adapter.stages)

    main(["run", str(ws)], adapter=adapter)

    assert len(adapter.stages) == calls


def test_a_change_that_reaches_no_scene_redoes_nothing(
    booked: tuple[Path, CountingAdapter],
) -> None:
    ws, adapter = booked
    calls = len(adapter.stages)
    (ws / "overrides.yaml").write_text(
        yaml.safe_dump({"banned_words": ["zzz"], "notes": ["A note."]}), encoding="utf-8"
    )

    main(["run", str(ws)], adapter=adapter)

    assert len(adapter.stages) == calls
    assert query(ws, "select status from stages where stage = 'draft'") == [("done",)]
