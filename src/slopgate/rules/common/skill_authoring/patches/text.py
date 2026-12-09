"""Source text split into logical lines whose original endings survive edits."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

LineEnding = Literal["\n", "\r\n", "\r"]
BOM: Final = "\ufeff"
_LF: Final[LineEnding] = "\n"
_ENDINGS: Final[dict[str, LineEnding]] = {"\r\n": "\r\n", "\r": "\r", "\n": "\n"}
_ENDING_PATTERN: Final = re.compile(r"\r\n|\r|\n")


@dataclass(frozen=True, slots=True)
class SourceLine:
    """One logical line paired with the ending found in the source file."""

    text: str
    ending: LineEnding | None


@dataclass(frozen=True, slots=True)
class Replacement:
    """Scheduled replacement of ``old_len`` source lines starting at ``start``."""

    start: int
    old_len: int
    new_lines: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SourceText:
    """A decoded file body with its preferred ending and optional BOM marker."""

    lines: tuple[SourceLine, ...]
    preferred_ending: LineEnding
    has_bom: bool

    @classmethod
    def parse(cls, contents: str) -> SourceText:
        has_bom = contents.startswith(BOM)
        body = contents[len(BOM) :] if has_bom else contents
        lines: list[SourceLine] = []
        preferred: LineEnding | None = None
        cursor = 0
        line_start = 0
        while cursor < len(body):
            match = _ENDING_PATTERN.match(body, cursor)
            if match is None:
                cursor += 1
                continue
            ending = _ENDINGS[match.group()]
            if preferred is None:
                preferred = ending
            lines.append(SourceLine(body[line_start:cursor], ending))
            cursor = match.end()
            line_start = cursor
        if line_start < len(body):
            lines.append(SourceLine(body[line_start:], None))
        return cls(tuple(lines), preferred or _LF, has_bom)

    def apply(self, replacements: tuple[Replacement, ...]) -> str | None:
        """Return the rendered post-image, or ``None`` for overlapping edits."""
        rendered: list[SourceLine] = []
        cursor = 0
        for replacement in replacements:
            if replacement.start < cursor:
                return None
            rendered.extend(self.lines[cursor : replacement.start])
            rendered.extend(
                SourceLine(text, self.preferred_ending)
                for text in replacement.new_lines
            )
            cursor = replacement.start + replacement.old_len
        rendered.extend(self.lines[cursor:])
        parts = [BOM] if self.has_bom else []
        for line in rendered:
            parts.append(line.text)
            parts.append(line.ending or self.preferred_ending)
        return "".join(parts)
