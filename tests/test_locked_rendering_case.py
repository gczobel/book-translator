"""Seam: `check_rewrite`, the guard that a rewrite keeps every locked rendering."""

from types import SimpleNamespace
from typing import cast

import pytest

from book_translator.bible import Bible
from book_translator.stages.fidelity import check_rewrite


def bible_locking(*renderings: str) -> Bible:
    glossary = [SimpleNamespace(rendering=r, banned_variants=[]) for r in renderings]
    return cast(Bible, SimpleNamespace(glossary=glossary, motifs=[], banned_words=[]))


def test_a_capital_letter_does_not_count_as_losing_a_locked_rendering() -> None:
    bible = bible_locking("cúpula")

    # The owner's name for the place capitalises the locked common noun.
    check_rewrite("La cúpula Aurora era vieja.", "La Cúpula de Aurora era vieja.", bible, "b")
    check_rewrite("Cúpula, dijo.", "cúpula, dijo.", bible, "b")


def test_a_locked_rendering_that_is_really_gone_is_still_refused() -> None:
    bible = bible_locking("cúpula")

    with pytest.raises(ValueError, match="locked rendering"):
        check_rewrite("La cúpula era vieja.", "El domo era viejo.", bible, "b")
