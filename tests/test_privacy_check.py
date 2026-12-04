"""The private-names check: finds listed names in text without ever printing them."""

from pathlib import Path

from privacy.core import find_lines, parse_names
from privacy.run import run


def test_names_are_one_per_line_and_comments_and_blanks_are_ignored() -> None:
    assert parse_names("Ana\n\n# a comment\n  Luis Perez  \n") == ["Ana", "Luis Perez"]


def test_finds_the_line_numbers_of_whole_word_case_insensitive_matches() -> None:
    text = "nothing here\nSaid ANA quietly\nbanana is not a match\nLuis Perez left"
    assert find_lines(text, ["ana", "Luis Perez"]) == [2, 4]


def test_a_name_with_regex_characters_is_taken_literally() -> None:
    assert find_lines("see a.b and axb", ["a.b"]) == [1]
    assert find_lines("axb only", ["a.b"]) == []


def test_clean_text_passes(tmp_path: Path) -> None:
    names = tmp_path / "names.txt"
    names.write_text("Ana\n")
    doc = tmp_path / "doc.md"
    doc.write_text("A test book with a loan word.\n")
    out: list[str] = []
    assert run(["--names-file", str(names), str(doc)], {}, out.append) == 0
    assert out == []


def test_a_match_fails_and_reports_only_the_file_and_line(tmp_path: Path) -> None:
    names = tmp_path / "names.txt"
    names.write_text("Ana\n")
    doc = tmp_path / "doc.md"
    doc.write_text("fine\nAna said hi\n")
    out: list[str] = []
    assert run(["--names-file", str(names), str(doc)], {}, out.append) == 1
    assert out == [f"{doc}:2: contains a private name"]
    assert "Ana" not in "".join(out)


def test_names_can_come_from_the_environment(tmp_path: Path) -> None:
    doc = tmp_path / "doc.md"
    doc.write_text("Ana\n")
    out: list[str] = []
    assert run([str(doc)], {"PRIVATE_NAMES": "Ana\nLuis"}, out.append) == 1


def test_a_text_option_checks_a_string_such_as_a_pr_title() -> None:
    out: list[str] = []
    assert (
        run(
            ["--text", "Luis fixes it", "--label", "PR title"],
            {"PRIVATE_NAMES": "Luis"},
            out.append,
        )
        == 1
    )
    assert out == ["PR title:1: contains a private name"]


def test_no_deny_list_skips_with_a_note_and_passes() -> None:
    out: list[str] = []
    assert run(["--text", "anything"], {}, out.append) == 0
    assert out == ["private-names check skipped: no deny-list configured"]


def test_an_unreadable_names_file_is_an_error(tmp_path: Path) -> None:
    out: list[str] = []
    assert run(["--names-file", str(tmp_path / "missing.txt"), "--text", "x"], {}, out.append) == 2
