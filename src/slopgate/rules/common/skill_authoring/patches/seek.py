"""Forward line-sequence search ported from Codex ``seek_sequence`` semantics."""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

_DASH_CHARS: Final = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
_SINGLE_QUOTE_CHARS: Final = "\u2018\u2019\u201a\u201b"
_DOUBLE_QUOTE_CHARS: Final = "\u201c\u201d\u201e\u201f"
_SPACE_CHARS: Final = (
    "\u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000"
)
_FOLD_RULES: Final[tuple[tuple[str, str], ...]] = (
    (_DASH_CHARS, "-"),
    (_SINGLE_QUOTE_CHARS, "'"),
    (_DOUBLE_QUOTE_CHARS, '"'),
    (_SPACE_CHARS, " "),
)


def _fold_table() -> dict[int, str]:
    table: dict[int, str] = {}
    for characters, replacement in _FOLD_RULES:
        for character in characters:
            table[ord(character)] = replacement
    return table


_FOLD_TABLE: Final = _fold_table()
_Transform = Callable[[str], str]


def _first_match(
    lines: tuple[str, ...], pattern: tuple[str, ...], start: int, transform: _Transform
) -> int | None:
    last = len(lines) - len(pattern)
    for index in range(start, last + 1):
        matched = True
        for offset, expected in enumerate(pattern):
            if transform(lines[index + offset]) != transform(expected):
                matched = False
                break
        if matched:
            return index
    return None


def seek_sequence(
    lines: tuple[str, ...],
    pattern: tuple[str, ...],
    start: int,
    eof: bool = False,
) -> int | None:
    """Locate ``pattern`` at or after ``start`` using decreasing strictness."""
    if not pattern:
        return start
    if len(pattern) > len(lines):
        return None
    search_start = max(len(lines) - len(pattern), start) if eof else start
    passes: tuple[_Transform, ...] = (
        lambda line: line,
        lambda line: line.rstrip(),
        lambda line: line.strip(),
        lambda line: line.strip().translate(_FOLD_TABLE),
    )
    for transform in passes:
        found = _first_match(lines, pattern, search_start, transform)
        if found is not None:
            return found
    return None
