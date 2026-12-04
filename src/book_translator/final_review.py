"""The final review: what still needs a person, grouped, with a suggested fix for each finding.

`final-review` turns the open QA findings into cards, one per kind of finding. Each finding gets a
model verdict (fine, or fix with the exact span to replace and its replacement) and is written to
`final-review.yaml`. `finish` applies the answers: accept (a waiver with a reason), fix (the text
changes, recorded as an edit of stage `review`) or rule (a note added to the book's overrides).
Findings left unanswered stay open.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, model_validator

from book_translator.bible import Bible
from book_translator.epub import Epub
from book_translator.llm import LLM, LLMRequest
from book_translator.overrides import load_overrides, write_overrides
from book_translator.qa import waive
from book_translator.stages.context import bible_slice

FILE = "final-review.yaml"
PROMPT_VERSION = "final-review-v2"
KINDS = {
    "variety": "Words outside the chosen Spanish variety",
    "glossary": "A glossary term rendered another way",
    "banned_variant": "A word the bible bans",
    "names": "A name missing from the translation",
    "numbers": "A number that differs from the source",
    "motif": "A motif not kept word for word",
    "unresolved_finding": "A fidelity problem the pipeline could not settle",
}
_PROMPT = (
    "A QA check flagged this translated paragraph. Decide whether the finding is a false alarm "
    "(verdict fine) or the text should change (verdict fix). For a fix, give `old`: an exact span "
    "copied from the text, and `new`: its replacement, as short as possible. Say why in one short "
    "sentence. You see the source paragraph and the bible slice for it: follow its glossary, "
    "address grid, variety and the owner's notes. A short slice is not a reason to call a finding "
    "fine."
)


class ReviewError(Exception):
    """An answer cannot be applied; nothing was changed."""


class Verdict(BaseModel):
    verdict: Literal["fine", "fix"]
    old: str = ""
    new: str = ""
    why: str = ""


def verdict_schema(text: str) -> type[Verdict]:
    class TextVerdict(Verdict):
        @model_validator(mode="after")
        def _a_fix_is_a_real_edit(self) -> "TextVerdict":
            if self.verdict == "fix" and (
                not self.old or self.old not in text or self.new == self.old
            ):
                raise ValueError(
                    "a fix needs `old` copied exactly from the text, and a different `new`"
                )
            return self

    return TextVerdict


def _text_of(db: sqlite3.Connection, block: str) -> str:
    return "\n".join(
        str(r[0])
        for r in db.execute("select text from targets where source = ? order by position", (block,))
    )


def build(
    db: sqlite3.Connection, llm: LLM, bible: Bible, model: str, source: Epub
) -> list[dict[str, Any]]:
    """The cards for the open findings, each finding with its verdict. The model sees the source
    paragraph too, and the bible slice is picked from it (the bible's terms are English)."""
    chapter_of = {
        b.id: n
        for n, chapter in enumerate(source.book().chapters)
        for scene in chapter.scenes
        for b in scene.blocks
    }
    cards: dict[str, dict[str, Any]] = {}
    seen: dict[tuple[str, str], int] = {}
    for check, block, message in db.execute(
        "select check_name, block, message from qa_findings order by id"
    ).fetchall():
        n = seen[(check, block)] = seen.get((check, block), -1) + 1
        text = _text_of(db, block)
        original = source.encode_block(block).text
        request = LLMRequest(
            stage="final_review",
            prompt_version=PROMPT_VERSION,
            model=model,
            prompt=_PROMPT,
            bible_slice=bible_slice(bible, original, chapter_of.get(block, 0), [block]),
            source_text=json.dumps(
                {"finding": {"check": check, "message": message, "source": original, "text": text}},
                ensure_ascii=False,
            ),
        )
        verdict = llm.call(request, verdict_schema(text)).output
        card = cards.setdefault(check, {"id": check, "title": KINDS.get(check, check), "items": []})
        card["items"].append(
            {
                "id": f"{check}:{block}:{n}",
                "check": check,
                "block": block,
                "message": message,
                "text": text,
                "verdict": verdict.verdict,
                "old": verdict.old,
                "new": verdict.new,
                "why": verdict.why,
            }
        )
    return list(cards.values())


def write(workspace: Path, cards: list[dict[str, Any]]) -> Path:
    path = workspace / FILE
    path.write_text(
        yaml.safe_dump({"cards": cards}, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )
    return path


def _load(workspace: Path) -> dict[str, dict[str, Any]]:
    path = workspace / FILE
    if not path.is_file():
        raise ReviewError(f"{FILE} not found: run `final-review` first")
    cards = yaml.safe_load(path.read_text(encoding="utf-8"))["cards"]
    return {i["id"]: i for c in cards for i in c["items"]}


def apply(db: sqlite3.Connection, workspace: Path, choices: dict[str, Any]) -> list[str]:
    """Apply the answers; returns one line per answer. Checks every answer first."""
    items = _load(workspace)
    for item_id, choice in choices.items():
        if item_id not in items:
            raise ReviewError(f"unknown item {item_id!r}")
        action = choice.get("action")
        if action not in ("accept", "fix", "rule"):
            raise ReviewError(f"{item_id}: the action must be accept, fix or rule")
        item = items[item_id]
        if action == "fix" and item["old"] not in _text_of(db, item["block"]):
            raise ReviewError(
                f"{item_id}: the span {item['old']!r} is no longer in the text of {item['block']}"
            )
        if action == "rule" and not str(choice.get("note", "")).strip():
            raise ReviewError(f"{item_id}: a rule needs a note")
    lines: list[str] = []
    accepted: set[tuple[str, str]] = set()
    for item_id, choice in choices.items():
        item, action = items[item_id], choice["action"]
        if action == "accept":
            key = (item["check"], item["block"])
            if key not in accepted:
                waive(db, item["check"], [item["block"]], choice.get("reason", "") or item["why"])
                accepted.add(key)
            lines.append(f"{item_id}: accepted")
        elif action == "fix":
            _fix(db, item, str(choice.get("new") or item["new"]))
            lines.append(f"{item_id}: text changed")
        else:
            overrides = load_overrides(workspace)
            overrides.notes.append(str(choice["note"]).strip())
            write_overrides(workspace, overrides)
            lines.append(f"{item_id}: rule added to the overrides")
    return lines


def _fix(db: sqlite3.Connection, item: dict[str, Any], new: str) -> None:
    for position, text in db.execute(
        "select position, text from targets where source = ? order by position", (item["block"],)
    ).fetchall():
        if item["old"] in text:
            with db:
                db.execute(
                    "update targets set text = ? where source = ? and position = ?",
                    (text.replace(item["old"], new, 1), item["block"], position),
                )
                db.execute(
                    "insert into polish_edits (stage, block, position, old, new)"
                    " values ('review', ?, ?, ?, ?)",
                    (item["block"], position, item["old"], new),
                )
            return
