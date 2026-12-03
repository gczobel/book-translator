"""The skill only names commands and files that exist, so it cannot drift from the CLI."""

import argparse
import re
from pathlib import Path

import yaml

from book_translator.cli import _parser
from book_translator.reference import ROLES

ROOT = Path(__file__).parent.parent
SKILL = ROOT / ".claude" / "skills" / "translate-book" / "SKILL.md"


def _subcommands() -> dict[str, argparse.ArgumentParser]:
    parser = _parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            return dict(action.choices)
    raise AssertionError("no subcommands")


def test_the_skill_has_a_name_and_a_description() -> None:
    front = SKILL.read_text().split("---")[1]
    loaded = yaml.safe_load(front)
    assert loaded["name"] == "translate-book" and len(loaded["description"]) > 40


def test_every_command_it_names_is_a_real_subcommand_and_every_flag_exists() -> None:
    text = SKILL.read_text()
    subcommands = _subcommands()
    named = set(
        re.findall(r"`(?:uv run book-translator )?(init|run|approve|status|export)\b", text)
    )
    assert named <= set(subcommands)
    flags = set(re.findall(r"`[^`]*?(--[a-z-]+)", text))
    known = {f for sub in subcommands.values() for a in sub._actions for f in a.option_strings}
    assert flags <= known, flags - known


def test_the_roles_it_lists_are_the_roles_the_cli_accepts() -> None:
    text = SKILL.read_text()
    assert all(role in text for role in ROLES)


def test_the_files_it_points_to_exist() -> None:
    for path in re.findall(r"`(docs/[\w/.-]+\.md)`", SKILL.read_text()):
        assert (ROOT / path).is_file(), path
