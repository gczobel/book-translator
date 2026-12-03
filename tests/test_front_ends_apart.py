"""The engine writes cards and reads choices; only a front end turns them into a page."""

from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "src" / "book_translator"


def test_no_engine_module_imports_a_front_end_or_builds_html() -> None:
    # the command line is the one place a front end is switched on; credits.py writes a book page
    for path in PACKAGE.glob("*.py"):
        if path.name in ("cli.py", "credits.py"):
            continue
        text = path.read_text(encoding="utf-8")
        assert "book_translator.frontends" not in text, path.name
        assert "<html" not in text.lower(), path.name
