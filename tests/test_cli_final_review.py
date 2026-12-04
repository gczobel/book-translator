"""Seam 1: the CLI. The final review: findings grouped into cards, then the answers applied."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
import yaml

from book_translator import main
from book_translator.llm import LLMRequest, RawAnswer
from test_cli_bible_part2 import EPUB
from test_cli_draft import source_ids
from test_cli_fidelity import query, target_text
from test_cli_polish import PolishAdapter

TEXT = "It was a quiet evening."


class ReviewAdapter(PolishAdapter):
    """Answers the final-review call: a fix for any text with `evening`, otherwise `fine`."""

    def __init__(self) -> None:
        super().__init__()
        self.review_requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        if request.stage != "final_review":
            return super().complete(request, key, attempt)
        self.review_requests.append(request)
        item = json.loads(request.source_text)["finding"]
        if "evening" in item["text"]:
            answer = {"verdict": "fix", "old": "evening", "new": "night", "why": "reads better"}
        else:
            answer = {"verdict": "fine", "old": "", "new": "", "why": "a known false alarm"}
        return RawAnswer(json.dumps(answer))


def workspace(tmp_path: Path) -> tuple[Path, ReviewAdapter]:
    ws = tmp_path / "ws"
    adapter = ReviewAdapter()
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    main(["run", str(ws), "--review", "none"], adapter=adapter)
    ids = source_ids()
    with sqlite3.connect(ws / "book.sqlite") as db:
        db.execute("delete from qa_findings")
        db.executemany(
            "insert into qa_findings (check_name, block, message) values (?, ?, ?)",
            [
                ("variety", ids[1], "'evening' is not allowed here"),
                ("variety", ids[2], "another one"),
                ("names", ids[3], "the name 'Ana' is not in the target"),
            ],
        )
        db.execute("update stages set status = 'failed' where stage = 'qa'")
    return ws, adapter


def cards(ws: Path) -> list[dict[str, Any]]:
    loaded: dict[str, Any] = yaml.safe_load((ws / "final-review.yaml").read_text(encoding="utf-8"))
    return list(loaded["cards"])


def test_findings_are_grouped_by_kind_with_a_verdict_and_a_suggested_fix(tmp_path: Path) -> None:
    ws, adapter = workspace(tmp_path)

    main(["final-review", str(ws)], adapter=adapter)

    by_kind = {c["id"]: c for c in cards(ws)}
    assert set(by_kind) == {"variety", "names"}
    first = by_kind["variety"]["items"][0]
    assert (first["verdict"], first["old"], first["new"]) == ("fix", "evening", "night")
    assert first["text"] == TEXT
    assert by_kind["names"]["items"][0]["verdict"] == "fine"
    assert len(adapter.review_requests) == 3


def run_choices(ws: Path, tmp_path: Path, choices: dict[str, Any]) -> None:
    path = tmp_path / "choices.json"
    path.write_text(json.dumps(choices))
    main(["finish", str(ws), "--choices", str(path)])


def item_ids(ws: Path) -> list[str]:
    return [i["id"] for c in cards(ws) for i in c["items"]]


def test_a_fix_replaces_the_span_and_is_recorded_as_a_review_edit(tmp_path: Path) -> None:
    ws, adapter = workspace(tmp_path)
    main(["final-review", str(ws)], adapter=adapter)
    fix_id = next(i for i in item_ids(ws) if i.startswith("variety"))

    run_choices(ws, tmp_path, {fix_id: {"action": "fix", "new": "dusk"}})

    assert target_text(ws, source_ids()[1]) == "It was a quiet dusk."
    assert query(ws, "select stage, old, new from polish_edits where stage = 'review'") == [
        ("review", "evening", "dusk")
    ]


def test_an_accept_waives_the_finding_with_the_reason(tmp_path: Path) -> None:
    ws, adapter = workspace(tmp_path)
    main(["final-review", str(ws)], adapter=adapter)
    names_id = next(i for i in item_ids(ws) if i.startswith("names"))

    run_choices(ws, tmp_path, {names_id: {"action": "accept", "reason": "Ana is renamed"}})

    assert query(ws, "select reason from qa_waivers where check_name = 'names'") == [
        ("Ana is renamed",)
    ]


def test_a_rule_is_added_to_the_overrides_as_a_note(tmp_path: Path) -> None:
    ws, adapter = workspace(tmp_path)
    main(["final-review", str(ws)], adapter=adapter)
    item = item_ids(ws)[0]

    run_choices(ws, tmp_path, {item: {"action": "rule", "note": "Nobles may say vosotros."}})

    assert (
        "Nobles may say vosotros." in yaml.safe_load((ws / "overrides.yaml").read_text())["notes"]
    )


def test_findings_not_answered_stay_open(tmp_path: Path) -> None:
    ws, adapter = workspace(tmp_path)
    main(["final-review", str(ws)], adapter=adapter)

    with pytest.raises(SystemExit, match="nothing to apply"):
        run_choices(ws, tmp_path, {})

    assert query(ws, "select count(*) from qa_findings") == [(3,)]


def test_an_unknown_item_or_a_span_not_in_the_text_is_refused_naming_it(tmp_path: Path) -> None:
    ws, adapter = workspace(tmp_path)
    main(["final-review", str(ws)], adapter=adapter)
    path = tmp_path / "choices.json"

    path.write_text(json.dumps({"no-such:item": {"action": "accept"}}))
    with pytest.raises(SystemExit, match="no-such:item"):
        main(["finish", str(ws), "--choices", str(path)])

    with sqlite3.connect(ws / "book.sqlite") as db:
        db.execute(
            "update targets set text = 'Something else.' where source = ?", (source_ids()[1],)
        )
    fix_id = next(i for i in item_ids(ws) if i.startswith("variety"))
    path.write_text(json.dumps({fix_id: {"action": "fix", "new": "dusk"}}))
    with pytest.raises(SystemExit, match="evening"):
        main(["finish", str(ws), "--choices", str(path)])
