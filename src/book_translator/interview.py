"""The `init` interview: a few questions about the book, each with a default.

The answers become the workspace's owner overrides (`overrides.yaml`) and its variety. Address
forms are not asked here: the characters are not known until the analysis, and its gate asks.
"""

from collections.abc import Callable

from book_translator.overrides import GlossaryOverride, Overrides

VARIETIES = ("peninsular", "rioplatense", "neutral")
DEFAULT_VARIETY = "neutral"

Read = Callable[[str], str]


def _ask(question: str, default: str, read: Read) -> str:
    shown = f" [{default}]" if default else " [none]"
    return read(f"{question}{shown}: ").strip() or default


def _list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def _terms(text: str) -> list[GlossaryOverride]:
    """`term=rendering` pairs separated by commas; a part with no `=` is ignored."""
    pairs = [part.split("=", 1) for part in _list(text) if "=" in part]
    return [GlossaryOverride(term=t.strip(), rendering=r.strip()) for t, r in pairs if t and r]


def interview(read: Read, variety: str | None = None) -> tuple[str, Overrides]:
    """Ask the questions and return the variety and the overrides they give."""
    while variety not in VARIETIES:
        variety = _ask(f"Spanish variety ({', '.join(VARIETIES)})", DEFAULT_VARIETY, read)
    banned = _list(_ask("Words that must never appear (comma-separated)", "", read))
    terms = _terms(_ask("Key terms as term=rendering (comma-separated)", "", read))
    note = _ask("Register or style rule to follow (one sentence)", "", read)
    overrides = Overrides(
        variety=None, banned_words=banned, glossary=terms, notes=[note] if note else []
    )
    return variety, overrides


def defaults() -> tuple[str, Overrides]:
    """What `--yes` takes: the default variety and no overrides."""
    return DEFAULT_VARIETY, Overrides()
