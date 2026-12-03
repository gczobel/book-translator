"""The QA package keeps one import path and three parts that stand on their own."""

import sqlite3

from book_translator import qa
from book_translator.qa import base, checks, runner, waivers


def test_the_old_import_path_still_exposes_the_public_names() -> None:
    for name in ("Finding", "run_qa", "waive", "require_qa_clean", "contains", "STAGE"):
        assert hasattr(qa, name)


def test_base_holds_the_registry_and_the_text_helpers() -> None:
    assert base.contains("The Ghost", "ghost") and not base.contains("ghostly", "ghost")
    assert "glossary" in base.CHECKS and callable(checks.glossary_renderings)


def test_waivers_hash_targets_the_same_way_every_time() -> None:
    assert waivers.target_hash(["a", "b"]) == waivers.target_hash(["a", "b"])
    assert waivers.target_hash(["a"]) != waivers.target_hash(["b"])


def test_the_runner_creates_its_tables_and_reports_nothing_for_nothing() -> None:
    db = sqlite3.connect(":memory:")
    base.create_tables(db)
    assert runner.render([]) == qa.render([])
    assert db.execute("select count(*) from qa_findings").fetchone() == (0,)
