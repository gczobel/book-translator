"""Command line: fail when text, files or a commit message contain a name from the deny-list.

The deny-list is one name per line, read from --names-file, else $PRIVATE_NAMES_FILE, else the
value of $PRIVATE_NAMES (a CI secret). It lives outside the repository. Output carries only
the file and line, never the name, so a public CI log cannot leak it.
"""

import argparse
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from privacy.core import find_lines, parse_names


def _names(file: str | None, env: Mapping[str, str]) -> list[str] | None:
    path = file or env.get("PRIVATE_NAMES_FILE")
    if path:
        return parse_names(Path(path).read_text(encoding="utf-8"))
    if env.get("PRIVATE_NAMES"):
        return parse_names(env["PRIVATE_NAMES"])
    return None


def run(argv: Sequence[str], env: Mapping[str, str], write: Callable[[str], object]) -> int:
    parser = argparse.ArgumentParser(prog="privacy")
    parser.add_argument("paths", nargs="*", help="files to check")
    parser.add_argument("--names-file", help="the deny-list file (outside the repository)")
    parser.add_argument("--text", help="a string to check, such as a PR title or body")
    parser.add_argument("--label", default="text", help="how to name --text in the output")
    args = parser.parse_args(argv)
    try:
        names = _names(args.names_file, env)
    except OSError:
        write("private-names check failed: the deny-list cannot be read")
        return 2
    if names is None:
        write("private-names check skipped: no deny-list configured")
        return 0
    found = False
    sources: list[tuple[str, str]] = []
    if args.text is not None:
        sources.append((args.label, args.text))
    for path in args.paths:
        try:
            sources.append((path, Path(path).read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue  # binary or missing: nothing to read as text
    for label, text in sources:
        for number in find_lines(text, names):
            write(f"{label}:{number}: contains a private name")
            found = True
    return 1 if found else 0
