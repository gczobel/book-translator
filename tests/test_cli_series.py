"""Seam 1: the CLI. A series reference pre-fills the bible with names, terms and address forms."""

import json
from pathlib import Path
from typing import Any

import pytest

from book_translator import main
from book_translator.llm import LLMRequest, RawAnswer
from test_cli_bible_part2 import EPUB, Part2Adapter, part2
from test_cli_gate import GLOSSARY, REVIEW, bible, cards

EARLIER = (
    "El fantasma bajó la escalera de Londres. Sir Simon le dijo a Hiram: usted no entiende "
    "nada de esta casa, y Hiram respondió con calma."
)
GOOD: dict[str, Any] = {
    "terms": [
        {"term": "ghost", "rendering": "fantasma"},
        {"term": "London", "rendering": "Londres"},
    ],
    "address": [{"speaker": "Sir Simon", "addressee": "Hiram", "form": "usted"}],
}


class SeriesAdapter(Part2Adapter):
    def __init__(self, answers: list[dict[str, Any]]) -> None:
        super().__init__([json.dumps(part2(glossary=GLOSSARY))])
        self.answers = answers
        self.series_requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        if request.stage == "series":
            self.series_requests.append(request)
            return RawAnswer(json.dumps(self.answers[min(attempt, len(self.answers) - 1)]))
        return super().complete(request, key, attempt)


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(path), "--variety", "neutral"])
    return path


@pytest.fixture
def earlier(tmp_path: Path) -> Path:
    path = tmp_path / "book1.txt"
    path.write_text(EARLIER, encoding="utf-8")
    return path


def run(ws: Path, earlier: Path, adapter: SeriesAdapter) -> None:
    main(["run", str(ws), "--reference", str(earlier), "--role", "series"], adapter=adapter)


def test_terms_and_address_forms_enter_the_bible_with_their_source(ws: Path, earlier: Path) -> None:
    run(ws, earlier, SeriesAdapter([GOOD]))

    stored = bible(ws)
    ghost = next(g for g in stored["glossary"] if g["term"] == "ghost")
    assert (ghost["rendering"], ghost["origin"], ghost["source"]) == (
        "fantasma",
        "series",
        "book1.txt",
    )
    rule = next(r for r in stored["address_grid"] if r["speaker"] == "Sir Simon")
    assert rule["form"] == "usted" and "book1.txt" in rule["note"]


def test_the_gate_shows_where_each_rule_came_from_and_the_reader_can_overrule_it(
    ws: Path, earlier: Path
) -> None:
    run(ws, earlier, SeriesAdapter([GOOD]))

    card = next(c for c in cards(ws) if c["context"] and "ghost" in c["question"])
    assert "book1.txt" in card["why"]
    assert (ws / REVIEW).is_file()


def test_a_rendering_the_sample_does_not_contain_is_refused_and_retried(
    ws: Path, earlier: Path
) -> None:
    invented: dict[str, Any] = {
        "terms": [{"term": "ghost", "rendering": "espectro"}],
        "address": [],
    }
    adapter = SeriesAdapter([invented, GOOD])

    run(ws, earlier, adapter)

    assert len(adapter.series_requests) == 2
    assert next(g for g in bible(ws)["glossary"] if g["term"] == "ghost")["rendering"] == "fantasma"


def test_the_sample_reaches_only_the_series_request(ws: Path, earlier: Path) -> None:
    adapter = SeriesAdapter([GOOD])
    seen: list[LLMRequest] = []
    original = adapter.complete

    def spy(request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        seen.append(request)
        return original(request, key, attempt)

    adapter.complete = spy  # type: ignore[method-assign]
    run(ws, earlier, adapter)
    main(["approve", str(ws)])
    main(["run", str(ws)], adapter=adapter)

    holders = {
        r.stage for r in seen if "bajó la escalera" in " ".join(str(v) for v in vars(r).values())
    }
    assert holders == {"series"}
    assert {"draft"} <= {r.stage for r in seen}


def test_glossary_only_takes_the_terms_and_leaves_the_address_grid_alone(
    ws: Path, earlier: Path
) -> None:
    before = bible_after_run(ws, earlier, "glossary-only")

    ghost = next(g for g in before["glossary"] if g["term"] == "ghost")
    assert ghost["rendering"] == "fantasma"
    assert all(r["note"] == "" for r in before["address_grid"])


def bible_after_run(ws: Path, earlier: Path, role: str) -> dict[str, Any]:
    main(
        ["run", str(ws), "--reference", str(earlier), "--role", role],
        adapter=SeriesAdapter([GOOD]),
    )
    return bible(ws)


ENGLISH = "The ghost walked down the stairs of London. Sir Simon told Hiram the house was strange."


def test_with_the_english_original_both_texts_reach_the_request_and_unseen_terms_drop(
    ws: Path, earlier: Path, tmp_path: Path
) -> None:
    original = tmp_path / "book1.en.txt"
    original.write_text(ENGLISH, encoding="utf-8")
    both: dict[str, Any] = {
        "terms": [
            {"term": "ghost", "rendering": "fantasma"},
            {"term": "Hiram", "rendering": "Hiram"},
            {"term": "London", "rendering": "Londres"},
        ],
        "address": [],
    }
    adapter = SeriesAdapter([both])

    main(
        [
            "run",
            str(ws),
            "--reference",
            str(earlier),
            "--role",
            "series",
            "--reference-original",
            str(original),
        ],
        adapter=adapter,
    )

    payload = json.loads(adapter.series_requests[0].source_text)
    assert "ghost walked" in payload["english_original"]
    assert "bajó la escalera" in payload["spanish_edition"]
    rendered = {g["term"]: g["rendering"] for g in bible(ws)["glossary"]}
    assert rendered["ghost"] == "fantasma" and rendered["London"] == "Londres"
