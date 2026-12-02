"""ePubLibre style check over an exported EPUB. No LLM, no network.

The rules come from the Proyecto Scriptorium manuals (docs/reference/epublibre.md) and from the
checks of the community ePLValidator, re-implemented here from their plain-English description
(the validator's own code is not copied: its licence is non-commercial). The validator itself
barely looks at prose, so the typography and dialogue rules are ours, taken from the manuals.

`check_epub` returns findings, errors first. An error is a text or layout fault the pipeline
caused and can fix, so `export` fails on it. Metadata, cover and package faults mostly come from
the source EPUB; they are warnings for the owner to fix in the source. `export` writes the report next to the epubcheck one and never blocks on it.
"""

import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from lxml import etree

Severity = Literal["error", "warning"]

_XHTML = "{http://www.w3.org/1999/xhtml}"
_DC = "{http://purl.org/dc/elements/1.1/}"
_OPF = "{http://www.idpf.org/2007/opf}"
_NCX = "{http://www.daisy.org/z3986/2005/ncx/}"
_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
_LANGUAGES = {"es", "ca", "de", "en", "eo", "eu", "fr", "gl", "it", "pt", "sv", "zh"}
_FRONT_PAGES = {
    "cubierta",
    "sinopsis",
    "titulo",
    "info",
    "credits",
    "dedicatoria",
    "epigrafe",
    "autor",
    "notas",
    "nav",
    "toc",
}  # fixed pages: their text is the base template's, not the translation's
_COVER_MIN, _COVER_MAX, _COVER_RATIO = (600, 900), (1600, 2400), 1.5


@dataclass(frozen=True)
class EplFinding:
    code: str
    severity: Severity
    where: str
    message: str


# (code, severity, pattern, message): run on the text of each paragraph (inline tags removed).
_TEXT_RULES: tuple[tuple[str, Severity, re.Pattern[str], str], ...] = (
    ("E1_dots", "error", re.compile(r"\.\.\."), "three dots: write the ellipsis character …"),
    (
        "E2_after",
        "error",
        re.compile(r"[…?!]\.(?!\.)"),
        "a period after … ? or ! (an abbreviation before … is the only exception)",
    ),
    (
        "Q4_no_period",
        "error",
        re.compile(r"[?!…][»”]\s+(?=[A-ZÁÉÍÓÚÑ¿¡«])"),
        "the sentence ends after the closing quote: put a period after » ",
    ),
    ("D1_hyphen", "error", re.compile(r"^[-–]\s?\S"), "dialogue opens with a raya —, not - or –"),
    ("D3_end", "error", re.compile(r"—\s*$"), "a paragraph never ends with a raya"),
    ("D2_spaced", "error", re.compile(r"\s—\s"), "a raya has no space on one of its sides"),
    (
        "D2_glued",
        "warning",
        re.compile(r"[A-Za-zÁ-úñÑ]—[A-Za-zÁ-úñÑ]"),
        "raya between letters (English style): use ' —inciso— '",
    ),
    (
        "D4_comma",
        "error",
        re.compile(r"[,;]\s—[a-záéíóúñ]"),
        "punctuation before the inciso belongs after the closing raya",
    ),
    ("S_spdash", "error", re.compile(r"\s[-–]\s"), "spaced hyphen or en dash used as a dash"),
    (
        "E90_dash",
        "error",
        re.compile("[‐-–―‾─━]"),
        "wrong dash character: only the raya U+2014 is accepted",
    ),
    (
        "E91_special",
        "error",
        re.compile("[\u0080-\u009f᪰-᫿᷀-᷿ - ‌-‏⃐-⃿]"),
        "special space, control or combining character",
    ),
    ("Q2_straight", "error", re.compile(r"[\"']"), "straight quote or apostrophe"),
    ("Q1_nest", "error", re.compile(r"«[^»]*«"), "« inside «: nest with “ ”"),
    ("P_double_space", "warning", re.compile(r"[^\S ]{2,}"), "two spaces in a row"),
    (
        "P1_sp_before",
        "warning",
        re.compile(r"\s[,.;:?!…»”’)\]]"),
        "space before closing or simple punctuation",
    ),
    ("P1_sp_after", "warning", re.compile(r"[«“‘¿¡(\[]\s"), "space after an opening sign"),
    ("W15_times", "warning", re.compile(r"(?i)\d[\s ]*x[\s ]*\d"), "x between numbers"),
)

# Whole paragraph is quoted speech: dialogue that is not laid out with the raya.
_QUOTED_SPEECH = re.compile(r"^«[^«»]*»[.,]?(?:\s|$)")


def check_epub(path: Path) -> list[EplFinding]:
    findings: list[EplFinding] = []
    with zipfile.ZipFile(path) as zf:
        findings += _zip_layout(zf)
        opf_name = _opf_name(zf)
        if opf_name is None:
            return [EplFinding("E1", "error", "META-INF/container.xml", "no OPF found")]
        opf = etree.fromstring(zf.read(opf_name))
        base = opf_name.rpartition("/")[0]
        findings += _metadata(zf, opf, base)
        findings += _sections(zf, opf, base)
        findings += _cover(zf, opf, base)
    order = {"error": 0, "warning": 1}
    return sorted(findings, key=lambda f: (order[f.severity], f.code, f.where))


def render(findings: list[EplFinding]) -> str:
    """The report as plain text, one finding per line, with the count of each code."""
    if not findings:
        return "ePubLibre style check: no findings\n"
    lines = [f"{f.severity.upper():7} {f.code:14} {f.where}: {f.message}" for f in findings]
    errors = sum(f.severity == "error" for f in findings)
    lines.append(f"\n{errors} errors, {len(findings) - errors} warnings")
    return "\n".join(lines) + "\n"


def _zip_layout(zf: zipfile.ZipFile) -> list[EplFinding]:
    infos = zf.infolist()
    if not infos or infos[0].filename != "mimetype":
        return [EplFinding("E78", "error", "zip", "mimetype must be the first file")]
    out: list[EplFinding] = []
    if infos[0].compress_type != zipfile.ZIP_STORED:
        out.append(
            EplFinding("E78", "error", "mimetype", "mimetype must be stored, not compressed")
        )
    if zf.read("mimetype") != b"application/epub+zip":
        out.append(EplFinding("E78", "error", "mimetype", "mimetype must be application/epub+zip"))
    names = [i.filename for i in infos]
    out += [
        EplFinding("E79", "error", n, "duplicate entry in the zip")
        for n in sorted({n for n in names if names.count(n) > 1})
    ]
    return out


def _opf_name(zf: zipfile.ZipFile) -> str | None:
    try:
        root = etree.fromstring(zf.read("META-INF/container.xml"))
    except KeyError:
        return None
    for node in root.iter():
        if node.tag.endswith("rootfile"):
            return str(node.get("full-path"))
    return None


def _metadata(zf: zipfile.ZipFile, opf: etree._Element, base: str) -> list[EplFinding]:
    out: list[EplFinding] = []
    meta = opf.find(f"{_OPF}metadata")
    if meta is None:
        return [EplFinding("E1", "warning", "OPF", "no metadata")]

    def one(tag: str) -> str:
        return " ".join((meta.findtext(f"{_DC}{tag}") or "").split())

    for tag in ("title", "creator", "language", "description"):
        if not one(tag):
            out.append(EplFinding("E2", "warning", f"OPF dc:{tag}", "missing or empty"))
    if one("language") and one("language").split("-")[0] not in _LANGUAGES:
        out.append(
            EplFinding("E2", "warning", "OPF dc:language", f"{one('language')!r} not accepted")
        )
    identifier = one("identifier")
    uuid = identifier.removeprefix("urn:uuid:")
    if not _UUID.fullmatch(uuid):
        out.append(EplFinding("E4", "warning", "OPF BookId", f"{identifier!r} is not a UUID"))
    elif uuid.replace("-", "").strip("0") == "":
        out.append(EplFinding("E3", "warning", "OPF BookId", "the BookId is all zeros"))
    for creator in meta.findall(f"{_DC}creator"):
        file_as = creator.get(f"{_OPF}file-as") or ""
        if not file_as:
            out.append(EplFinding("E36", "warning", "OPF dc:creator", "file-as is missing"))
        elif "," not in file_as and " " in file_as:
            out.append(EplFinding("E36", "warning", "OPF dc:creator", "file-as has no comma"))
    publisher = one("publisher")
    if publisher and publisher != "ePubLibre":
        out.append(EplFinding("E7", "warning", "OPF dc:publisher", f"{publisher!r}, not ePubLibre"))
    for node in meta.findall(f"{_OPF}meta"):
        if (node.get("name") or "").startswith("calibre:") and node.get("name") != "calibre:series":
            out.append(EplFinding("E93", "warning", "OPF", f"forbidden entry {node.get('name')}"))
    ncx = _ncx(zf, opf, base)
    if ncx is not None:
        uid = next(
            (m.get("content") for m in ncx.iter(f"{_NCX}meta") if m.get("name") == "dtb:uid"), None
        )
        if uid and uid != identifier and uid != uuid:
            out.append(
                EplFinding("E6", "warning", "toc.ncx", "dtb:uid differs from the OPF BookId")
            )
    else:
        out.append(EplFinding("E88", "warning", "toc.ncx", "missing"))
    if opf.find(f"{_OPF}guide") is None:
        out.append(EplFinding("E89", "warning", "OPF", "no <guide>"))
    return out


def _ncx(zf: zipfile.ZipFile, opf: etree._Element, base: str) -> etree._Element | None:
    for item in opf.iter(f"{_OPF}item"):
        if item.get("media-type") == "application/x-dtbncx+xml":
            return etree.fromstring(zf.read(_join(base, str(item.get("href")))))
    return None


def _join(base: str, href: str) -> str:
    return f"{base}/{href}" if base else href


def _spine_files(opf: etree._Element, base: str) -> list[str]:
    manifest = {i.get("id"): i.get("href") for i in opf.iter(f"{_OPF}item")}
    return [
        _join(base, str(manifest[r.get("idref")]))
        for r in opf.iter(f"{_OPF}itemref")
        if r.get("idref") in manifest
    ]


def _sections(zf: zipfile.ZipFile, opf: etree._Element, base: str) -> list[EplFinding]:
    out: list[EplFinding] = []
    defined: set[str] = set()
    used: dict[str, str] = {}
    for item in opf.iter(f"{_OPF}item"):
        href = _join(base, str(item.get("href")))
        if href not in zf.namelist():
            out.append(EplFinding("E96", "error", href, "in the manifest but not in the zip"))
        elif item.get("media-type") == "text/css":
            defined |= set(re.findall(r"\.([\w-]+)", zf.read(href).decode("utf-8", "replace")))
    previous = ""
    for name in _spine_files(opf, base):
        front = Path(name).stem.lower() in _FRONT_PAGES
        if name not in zf.namelist():
            continue
        try:
            root = etree.fromstring(zf.read(name))
        except etree.XMLSyntaxError:
            out.append(EplFinding("E1", "error", name, "not well-formed XML"))
            continue
        if not (root.get("lang") or root.get("{http://www.w3.org/XML/1998/namespace}lang")):
            out.append(EplFinding("E126", "warning", name, "no lang / xml:lang on <html>"))
        if not "".join(root.xpath("string(//*[local-name()='title'])")).strip():  # type: ignore[arg-type]
            out.append(EplFinding("E127", "warning", name, "no <title>"))
        for el in root.iter():
            for cls in (el.get("class") or "").split():
                used.setdefault(cls, name)
        for index, p in enumerate(root.iter(f"{_XHTML}p"), 1):
            text = _paragraph_text(p)
            where = f"{name} p{index}"
            if not text.strip() and not len(p):
                out.append(EplFinding("E119", "error", where, "empty paragraph"))
                continue
            if text == previous and text.strip():
                out.append(EplFinding("W14", "warning", where, "duplicated paragraph"))
            previous = text
            if not front:
                out += list(_text_findings(text, where))
        if not front:
            out += _mixed_dialogue(root, name)
    for cls, where in sorted(used.items()):
        if defined and cls not in defined:
            out.append(
                EplFinding("E71", "warning", where, f"class {cls!r} is not defined in the CSS")
            )
    return out


def _paragraph_text(p: etree._Element) -> str:
    return "".join(str(t) for t in p.itertext())


def _text_findings(text: str, where: str) -> Iterator[EplFinding]:
    for code, severity, pattern, message in _TEXT_RULES:
        if match := pattern.search(text):
            start = max(match.start() - 25, 0)
            yield EplFinding(code, severity, where, f"{message} …{text[start : match.end() + 25]}…")
    if text.count("¿") != text.count("?") or text.count("¡") != text.count("!"):
        if not text.startswith(("—", "«")) or text.count("¿") > text.count("?"):
            yield EplFinding("P2_inv", "warning", where, "¿ ? or ¡ ! do not pair in this paragraph")


def _mixed_dialogue(root: etree._Element, name: str) -> list[EplFinding]:
    """The book sets speech with the raya: a whole paragraph quoted in « » is a layout error."""
    return [
        EplFinding("D0_layout", "error", f"{name} p{n}", f"speech set in « »: {text[:60]}…")
        for n, p in enumerate(root.iter(f"{_XHTML}p"), 1)
        if _QUOTED_SPEECH.match(text := _paragraph_text(p).strip())
    ]


def _cover(zf: zipfile.ZipFile, opf: etree._Element, base: str) -> list[EplFinding]:
    meta = opf.find(f"{_OPF}metadata")
    cover_id = next(
        (m.get("content") for m in (meta if meta is not None else []) if m.get("name") == "cover"),
        None,
    )
    if cover_id is None:
        return [EplFinding("E63", "warning", "OPF", "no cover declared (<meta name='cover'>)")]
    href = next((i.get("href") for i in opf.iter(f"{_OPF}item") if i.get("id") == cover_id), None)
    if href is None or _join(base, href) not in zf.namelist():
        return [EplFinding("E64", "warning", "OPF", "the declared cover image does not exist")]
    size = _image_size(zf.read(_join(base, href)))
    if size is None:
        return [EplFinding("E29", "warning", href, "cover size could not be read")]
    width, height = size
    out: list[EplFinding] = []
    if not (_COVER_MIN[0] <= width <= _COVER_MAX[0] and _COVER_MIN[1] <= height <= _COVER_MAX[1]):
        out.append(
            EplFinding(
                "E27", "warning", href, f"cover is {width}x{height}, outside 600x900..1600x2400"
            )
        )
    if abs(height / width - _COVER_RATIO) > 0.02:
        out.append(
            EplFinding("E28", "warning", href, f"cover ratio {height / width:.2f}, expected 1.50")
        )
    return out


def _image_size(data: bytes) -> tuple[int, int] | None:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] == b"\xff\xd8":
        index = 2
        while index + 9 < len(data):
            if data[index] != 0xFF:
                return None
            marker, length = data[index + 1], int.from_bytes(data[index + 2 : index + 4], "big")
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(data[index + 7 : index + 9], "big"), int.from_bytes(
                    data[index + 5 : index + 7], "big"
                )
            index += 2 + length
    return None
