"""Find private names in text. The names are data from outside the repository; never print them."""

import re


def parse_names(text: str) -> list[str]:
    """One name per line; blank lines and lines starting with # are ignored."""
    names = [line.strip() for line in text.splitlines()]
    return [name for name in names if name and not name.startswith("#")]


def find_lines(text: str, names: list[str]) -> list[int]:
    """1-based numbers of the lines holding a name as a whole word, ignoring case."""
    patterns = [re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE) for name in names]
    return [
        number
        for number, line in enumerate(text.splitlines(), start=1)
        if any(pattern.search(line) for pattern in patterns)
    ]
