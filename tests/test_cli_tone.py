"""Seam 1: the CLI. A tone reference gives the bible a voice and never lends its sentences."""

import json
from pathlib import Path

import pytest

from book_translator import main
from book_translator.llm import LLMRequest, RawAnswer
from book_translator.stages.tone import copied_run
from test_cli_bible_part2 import EPUB, Part2Adapter, part2
from test_cli_gate import bible

REFERENCE = (
    "La casa dormía bajo la lluvia mientras el viejo contaba sus monedas una por una, "
    "sin prisa y sin esperanza. Nadie volvió a preguntar por el hombre del sombrero gris."
)
DESCRIPTION = "Prosa pausada, frases largas y un narrador cercano e irónico; diálogo seco."


class ToneAdapter(Part2Adapter):
    def __init__(self, description: str = DESCRIPTION) -> None:
        super().__init__([json.dumps(part2())])
        self.description = description
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        self.requests.append(request)
        if request.stage == "tone":
            return RawAnswer(json.dumps({"description": self.description}))
        return super().complete(request, key, attempt)


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(path), "--variety", "neutral"])
    return path


@pytest.fixture
def reference(tmp_path: Path) -> Path:
    path = tmp_path / "voice.txt"
    path.write_text(REFERENCE, encoding="utf-8")
    return path


def test_the_voice_goes_into_the_bible_with_its_source_and_the_reference_stays_in_the_workspace(
    ws: Path, reference: Path
) -> None:
    main(["run", str(ws), "--reference", str(reference), "--role", "tone"], adapter=ToneAdapter())

    tone = bible(ws)["tone"]
    assert tone == {"description": DESCRIPTION, "source": "voice.txt"}
    assert (ws / "reference" / "voice.txt").read_text(encoding="utf-8") == REFERENCE


def test_no_sentence_of_the_reference_reaches_a_draft_polish_or_fidelity_prompt(
    ws: Path, reference: Path
) -> None:
    adapter = ToneAdapter()
    main(["run", str(ws), "--reference", str(reference), "--role", "tone"], adapter=adapter)
    main(["approve", str(ws)])
    main(["run", str(ws)], adapter=adapter)

    later = [r for r in adapter.requests if r.stage not in ("tone",)]
    assert any(r.stage == "draft" for r in later)
    for request in later:
        everything = " ".join(str(v) for v in vars(request).values())
        assert "contaba sus monedas" not in everything
    assert any(DESCRIPTION in r.bible_slice for r in later if r.stage == "draft")


def test_a_description_that_copies_the_reference_is_refused_and_retried() -> None:
    copied = "El viejo contaba sus monedas una por una sin prisa y sin esperanza, dijo."
    assert copied_run(copied.lower(), REFERENCE)
    assert not copied_run(DESCRIPTION, REFERENCE)


def test_a_reference_needs_a_role(ws: Path, reference: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["run", str(ws), "--reference", str(reference)], adapter=ToneAdapter())

    assert "--role" in str(stop.value)


def test_a_missing_reference_file_is_a_clear_error(ws: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as stop:
        main(["run", str(ws), "--reference", str(tmp_path / "nope.txt"), "--role", "tone"])

    assert "cannot read the reference" in str(stop.value)
