"""The ePubLibre style check: typography, dialogue layout and package rules, on a tiny EPUB."""

import zipfile
from pathlib import Path

from book_translator.epl_check import EplFinding, check_epub, render

CONTAINER = (
    '<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
    'version="1.0"><rootfiles><rootfile full-path="OEBPS/content.opf" '
    'media-type="application/oebps-package+xml"/></rootfiles></container>'
)
OPF = """<?xml version="1.0"?>
<package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="id">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">
<dc:title>Libro</dc:title><dc:creator opf:file-as="Autor, Ana">Ana Autor</dc:creator>
<dc:language>es</dc:language><dc:description>Sinopsis</dc:description>
<dc:identifier id="id">urn:uuid:3f2504e0-4f89-41d3-9a0c-0305e82c3301</dc:identifier>
</metadata>
<manifest><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>
<item id="c1" href="c1.xhtml" media-type="application/xhtml+xml"/></manifest>
<spine toc="ncx"><itemref idref="c1"/></spine><guide/></package>"""
NCX = (
    '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><head>'
    '<meta name="dtb:uid" content="urn:uuid:3f2504e0-4f89-41d3-9a0c-0305e82c3301"/></head></ncx>'
)


def epub(tmp_path: Path, *paragraphs: str) -> Path:
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    page = (
        '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" lang="es" xml:lang="es">'
        f"<head><title>Uno</title></head><body>{body}</body></html>"
    )
    path = tmp_path / "book.epub"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr("OEBPS/content.opf", OPF)
        zf.writestr("OEBPS/toc.ncx", NCX)
        zf.writestr("OEBPS/c1.xhtml", page)
    return path


def codes(findings: list[EplFinding]) -> set[str]:
    return {f.code for f in findings}


def test_a_clean_book_has_no_text_findings(tmp_path: Path) -> None:
    found = check_epub(epub(tmp_path, "—¿Qué demonios…? —preguntó Ivan.", "Salió de casa."))

    assert {f.code for f in found if f.severity == "error"} <= {"E63"}  # no cover in this tiny book


def test_typography_slips_are_errors(tmp_path: Path) -> None:
    found = check_epub(
        epub(tmp_path, "Espera... ¿qué?.", "«¡Hola!» Ivan saludó.", "- Hola", "Dijo 'no'.")
    )

    assert {"E1_dots", "E2_after", "Q4_no_period", "D1_hyphen", "Q2_straight"} <= codes(found)


def test_speech_set_in_guillemets_is_a_layout_error_but_a_fragment_is_not(tmp_path: Path) -> None:
    found = check_epub(epub(tmp_path, "«Trabajando».", "La otra soltó un «¡Ay!» y calló."))

    assert [f.where for f in found if f.code == "D0_layout"] == ["OEBPS/c1.xhtml p1"]


def test_a_raya_that_is_not_the_em_dash_is_an_error(tmp_path: Path) -> None:
    assert "E90_dash" in codes(check_epub(epub(tmp_path, "―Hola, dijo.")))


def test_empty_and_duplicated_paragraphs(tmp_path: Path) -> None:
    found = check_epub(epub(tmp_path, "", "Igual.", "Igual."))

    assert {"E119", "W14"} <= codes(found)


def test_a_book_without_ncx_or_with_a_wrong_uuid_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "bad.epub"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml", CONTAINER)
        zf.writestr(
            "OEBPS/content.opf",
            OPF.replace("3f2504e0-4f89", "nope").replace(
                '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>', ""
            ),
        )

    assert {"E4", "E88"} <= codes(check_epub(path))


def test_the_report_lists_errors_first_and_counts_them(tmp_path: Path) -> None:
    report = render(check_epub(epub(tmp_path, "Espera...")))

    assert "E1_dots" in report
    assert report.strip().splitlines()[-1].endswith("warnings")
    assert render([]) == "ePubLibre style check: no findings\n"
