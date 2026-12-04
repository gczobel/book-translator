"""Seam 1: the CLI. Hands-off, TK cards for the same term are settled together, once."""

import json
import sqlite3
from pathlib import Path
from typing import Any

from book_translator import main
from book_translator.llm import LLMRequest, RawAnswer
from test_cli_bible_part2 import EPUB
from test_cli_draft import source_ids, tk
from test_cli_fidelity import FidelityAdapter


def recurring(block: str, span: str, recommendation: str) -> dict[str, Any]:
    return tk(
        block=block,
        span=span,
        type="new recurring term",
        scope="recurring",
        recommendation=recommendation,
        excerpt=f"A line with {span}.",
        provisional=recommendation,
        candidates=[
            {"rendering": recommendation, "reason": "natural"},
            {"rendering": recommendation + " (b)", "reason": "other"},
        ],
    )


class GroupAdapter(FidelityAdapter):
    """Answers the group call with `base` for every card, and records the group requests."""

    def __init__(self, tks: list[dict[str, Any]], base: str = "aparato") -> None:
        super().__init__()
        self.tks = tks
        self.decide = lambda card: {"resolution": card["recommendation"], "confidence": 0.1}
        self.base = base
        self.group_requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest, key: str, attempt: int) -> RawAnswer:
        if request.stage != "tk_group":
            return super().complete(request, key, attempt)
        if attempt == 0:
            self.group_requests.append(request)
        cards = json.loads(request.source_text)["cards"]
        answer = {
            "base": self.base,
            "choices": [{"id": c["id"], "resolution": self.base} for c in cards],
        }
        return RawAnswer(json.dumps(answer))


def hands_off(tmp_path: Path, adapter: GroupAdapter) -> Path:
    ws = tmp_path / "ws"
    main(["init", str(EPUB), "--workspace", str(ws), "--variety", "neutral"])
    main(["run", str(ws), "--review", "none"], adapter=adapter)
    return ws


def resolutions(ws: Path) -> dict[str, str]:
    with sqlite3.connect(ws / "book.sqlite") as db:
        return dict(db.execute("select span, resolution from tks"))


def test_cards_whose_terms_end_alike_are_settled_in_one_call_with_one_base(tmp_path: Path) -> None:
    ids = source_ids()
    adapter = GroupAdapter(
        [
            recurring(ids[1], "gadget", "artilugio"),
            recurring(ids[2], "gadgets", "chisme"),
            recurring(ids[0], "paper cup", "vaso de papel"),
        ]
    )

    ws = hands_off(tmp_path, adapter)

    got = resolutions(ws)
    assert got["gadget"] == got["gadgets"] == "aparato"
    assert got["paper cup"] == "vaso de papel"  # alone: its own recommendation
    assert len(adapter.group_requests) == 1


def test_a_term_that_only_shares_a_modifier_is_not_grouped(tmp_path: Path) -> None:
    ids = source_ids()
    adapter = GroupAdapter(
        [
            recurring(ids[1], "Harbor Guard", "Guardia del Puerto"),
            recurring(ids[2], "Gate Guard", "Guardia de la Puerta"),
        ]
    )

    ws = hands_off(tmp_path, adapter)

    assert resolutions(ws) == {
        "Harbor Guard": "Guardia del Puerto",
        "Gate Guard": "Guardia de la Puerta",
    }
    assert adapter.group_requests == []
