"""The deterministic QA checks, registered by name."""

import re

from book_translator.inline import InlineCodeError
from book_translator.qa.base import (
    Finding,
    QAContext,
    check,
    contains,
    occurrences,
    rendered,
    rendered_count,
    renderings,
    source_text,
    target_text,
)
from book_translator.tolerance import plain as fold


@check("glossary")
def glossary_renderings(context: QAContext) -> list[Finding]:
    """A source block using a glossary term must carry its rendering."""
    return [
        Finding("glossary", block, f"{entry.term!r} should be rendered {entry.rendering!r}")
        for block in context.sources
        for entry in context.bible.glossary
        if contains(source_text(context, block), entry.term)
        and not rendered(target_text(context, block), entry.rendering)
    ]


@check("banned_variant")
def banned_variants(context: QAContext) -> list[Finding]:
    """A banned word is a finding where the source uses the term, unless the approved rendering
    stands as often as the term does: the banned word then translates something else (`ghosts`
    next to `phantasmata`)."""
    return [
        Finding("banned_variant", block, f"uses {variant!r}, banned for {entry.term!r}")
        for block in context.sources
        for entry in context.bible.glossary
        for variant in entry.banned_variants
        if contains(source_text(context, block), entry.term)
        and contains(target_text(context, block), variant)
        and rendered_count(target_text(context, block), entry.rendering)
        < occurrences(source_text(context, block), entry.term)
    ]


@check("banned_word")
def banned_words(context: QAContext) -> list[Finding]:
    """The owner's banned words, anywhere in the translation."""
    return [
        Finding("banned_word", block, f"uses {word!r}, which the owner banned")
        for block in context.sources
        for word in context.bible.banned_words
        if contains(target_text(context, block), word)
    ]


MIN_RATIO_LENGTH = 20  # shorter source blocks (titles, interjections) vary too much to compare


@check("omission")
def omissions(context: QAContext) -> list[Finding]:
    return [
        Finding("omission", block, "the source has text but the target is empty")
        for block in context.sources
        if source_text(context, block).strip() and not target_text(context, block).strip()
    ]


@check("length_ratio")
def length_ratios(context: QAContext) -> list[Finding]:
    low, high = context.length_band
    found = []
    for block in context.sources:
        source, target = source_text(context, block).strip(), target_text(context, block).strip()
        if len(source) < MIN_RATIO_LENGTH or not target:  # an empty target is an omission
            continue
        ratio = len(target) / len(source)
        if not low <= ratio <= high:
            found.append(
                Finding(
                    "length_ratio",
                    block,
                    f"target is {ratio:.2f} times the source's length (band {low} to {high})",
                )
            )
    return found


_NUMBER = re.compile(r"\d+(?:[.,\u00a0 ]\d{3})*(?:[.,]\d+)?")


_NAME = re.compile(r"[A-Z][\w'-]*")


_SENTENCE_END = '.!?\u2026"\u201c\u00ab\u2014:'


def _digits(number: str) -> str:
    return re.sub(r"\D", "", number)


_HONORIFIC_DOT = re.compile(r"\b(?:Mr|Mrs|Ms|Dr|Rev|Hon|St)\.$")


def _names(text: str) -> list[str]:
    """Capitalised words that are not merely the first word of a sentence."""
    found = []
    for match in _NAME.finditer(text):
        before = text[: match.start()].rstrip()
        if before and (before[-1] not in _SENTENCE_END or _HONORIFIC_DOT.search(before)):
            found.append(re.sub(r"['\u2019]s$", "", match.group()))
    return found


_UNITS = {
    w: i
    for i, w in enumerate(
        "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce"
        " quince dieciseis diecisiete dieciocho diecinueve veinte".split()
    )
}


_UNITS |= {"un": 1, "una": 1}


_UNITS |= {
    f"veinti{w}": 20 + n
    for w, n in (
        ("uno", 1),
        ("un", 1),
        ("dos", 2),
        ("tres", 3),
        ("cuatro", 4),
        ("cinco", 5),
        ("seis", 6),
        ("siete", 7),
        ("ocho", 8),
        ("nueve", 9),
    )
}


_TENS = {
    w: (i + 3) * 10
    for i, w in enumerate("treinta cuarenta cincuenta sesenta setenta ochenta noventa".split())
}


_HUNDREDS = {
    w: (i + 1) * 100
    for i, w in enumerate(
        "ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos"
        " ochocientos novecientos".split()
    )
}


_HUNDREDS["cien"] = 100


_WORD = re.compile(r"[a-z]+")


def spoken_numbers(text: str) -> set[int]:
    """The numbers a Spanish text writes in words ("cincuenta mil" -> 50000), as digits."""
    words = _WORD.findall(fold(text))
    found: set[int] = set()
    total = part = 0
    seen = False
    previous_tens = False

    def flush() -> None:
        nonlocal total, part, seen, previous_tens
        if seen:
            found.add(total + part)
        total = part = 0
        seen = previous_tens = False

    for word in words:
        if word in ("un", "una", "uno") and not previous_tens:
            continue  # an article, unless it ends a "treinta y un"
        elif word in _UNITS:
            part += _UNITS[word]
        elif word in _TENS:
            part += _TENS[word]
            previous_tens = True
        elif word in _HUNDREDS:
            part += _HUNDREDS[word]
        elif word == "y" and previous_tens:
            previous_tens = False
            continue
        elif word == "mil":
            total += (part or 1) * 1000
            part = 0
        elif word in ("millon", "millones"):
            total = (total + (part or 1)) * 1_000_000
            part = 0
        else:
            flush()
            continue
        seen = True
    flush()
    return found


@check("numbers")
def numbers(context: QAContext) -> list[Finding]:
    found = []
    for block in context.sources:
        text = target_text(context, block)
        target = {_digits(n) for n in _NUMBER.findall(text)}
        target |= {str(n) for n in spoken_numbers(text)}
        for number in _NUMBER.findall(source_text(context, block)):
            if _digits(number) not in target:
                found.append(
                    Finding("numbers", block, f"the number {number!r} is not in the target")
                )
    return found


_HONORIFICS = {"Mr", "Mrs", "Miss", "Ms", "Sir", "Lord", "Lady", "Dr", "Rev", "Hon", "Messrs"}


_TITLES = {  # ranks and roles that have a Spanish word of their own
    "Duke",
    "Duchess",
    "Dowager",
    "Earl",
    "Count",
    "Baron",
    "Prince",
    "Princess",
    "King",
    "Queen",
    "Ghost",
    "Minister",
    "Colonel",
    "Captain",
    "General",
    "Reverend",
    "Bishop",
    "Doctor",
}


_ARTICLE_START = re.compile(r"^(?:the|a|an)\s", re.IGNORECASE)


def _cast_names(context: QAContext) -> set[str]:
    """The capitalised words of the cast's names and aliases that stay as they are: not those of a
    description (`the American Minister`), an honorific or a single letter."""
    found = set()
    for member in context.bible.cast:
        for label in (member.name, *member.aliases):
            if _ARTICLE_START.match(label):
                continue
            found |= {
                w for w in _NAME.findall(label) if len(w) > 1 and w not in _HONORIFICS | _TITLES
            }
    return found


def _in_target(target: str, name: str) -> bool:
    """The name is there, whatever its accents, case or a plural s."""
    folded = fold(target)
    return any(contains(folded, form) for form in {fold(name), fold(name).removesuffix("s")})


@check("names")
def names(context: QAContext) -> list[Finding]:
    """A character's name in the source stays in the target, or appears as its glossary rendering.
    Other capitalised words (places, titles, nationalities) have Spanish forms of their own and
    are the glossary check's business."""
    rendering = {e.term: e.rendering for e in context.bible.glossary}
    cast = _cast_names(context)
    found = []
    for block in context.sources:
        target = target_text(context, block)
        for name in dict.fromkeys(_names(source_text(context, block))):
            if name in cast and not _in_target(target, name):
                if not rendered(target, rendering.get(name, "")):
                    found.append(Finding("names", block, f"the name {name!r} is not in the target"))
    return found


def _carries_exactly(text: str, rendering: str) -> bool:
    """A wording of the rendering is there, whole words, with its own spelling (a capital to open
    a sentence is the one thing that may differ)."""
    return any(
        re.search(rf"(?<!\w){re.escape(w[:1].upper() + w[1:])}(?!\w)", text) is not None
        or re.search(rf"(?<!\w){re.escape(w)}(?!\w)", text) is not None
        for w in renderings(rendering)
    )


@check("motif")
def motifs(context: QAContext) -> list[Finding]:
    """Wherever the source uses a motif, the target carries its locked rendering, exactly."""
    return [
        Finding("motif", block, f"motif {m.name!r} must be rendered {m.locked_rendering!r}")
        for block in context.sources
        for m in context.bible.motifs
        if contains(source_text(context, block), m.name)
        and not _carries_exactly(target_text(context, block), m.locked_rendering)
    ]


@check("inline_markup")
def inline_markup(context: QAContext) -> list[Finding]:
    """Every target block keeps its source block's inline codes balanced and legal."""
    found = []
    for block, pieces in context.targets.items():
        if block not in context.sources:
            continue
        try:
            context.sources[block].validate_pieces(pieces)
        except InlineCodeError as exc:
            found.append(Finding("inline_markup", block, str(exc)))
    return found


@check("open_tk")
def open_tks(context: QAContext) -> list[Finding]:
    return [Finding("open_tk", block, f"{tk} is still open") for tk, block in context.open_tks]


@check("unresolved_finding")
def unresolved_findings(context: QAContext) -> list[Finding]:
    """Fidelity edits that S7 could not settle within its retries."""
    return [Finding("unresolved_finding", block, why) for block, why in context.unresolved]
