"""Codex-native update chunk application over source text."""

from __future__ import annotations

from dataclasses import dataclass

from .seek import seek_sequence
from .text import Replacement, SourceText


@dataclass(frozen=True, slots=True)
class UpdateChunk:
    """Parsed old/new lines with explicit context-line indices."""

    change_context: str | None
    old_lines: tuple[str, ...]
    new_lines: tuple[str, ...]
    context_line_indices: tuple[tuple[int, int], ...]
    is_end_of_file: bool


def _segment_replacements(
    chunk: UpdateChunk,
    start: int,
    pattern: tuple[str, ...],
    new_lines: tuple[str, ...],
) -> tuple[Replacement, ...] | None:
    replacements: list[Replacement] = []
    old_start = 0
    new_start = 0
    for old_context, new_context in chunk.context_line_indices:
        if old_context >= len(pattern) or new_context >= len(new_lines):
            break
        if old_context < old_start or new_context < new_start:
            return None
        if old_start != old_context or new_start != new_context:
            replacements.append(
                Replacement(
                    start + old_start,
                    old_context - old_start,
                    new_lines[new_start:new_context],
                )
            )
        old_start = old_context + 1
        new_start = new_context + 1
    if old_start != len(pattern) or new_start != len(new_lines):
        replacements.append(
            Replacement(
                start + old_start,
                len(pattern) - old_start,
                new_lines[new_start:],
            )
        )
    return tuple(replacements)


def _locate_chunk(
    original: tuple[str, ...], chunk: UpdateChunk, cursor: int
) -> tuple[int, tuple[Replacement, ...], int] | None:
    pattern = chunk.old_lines
    new_lines = chunk.new_lines
    found = seek_sequence(original, pattern, cursor, chunk.is_end_of_file)
    if found is None and pattern and pattern[-1] == "":
        pattern = pattern[:-1]
        if new_lines and new_lines[-1] == "":
            new_lines = new_lines[:-1]
        found = seek_sequence(original, pattern, cursor, chunk.is_end_of_file)
    if found is None:
        return None
    replacements = _segment_replacements(chunk, found, pattern, new_lines)
    if replacements is None:
        return None
    return found, replacements, len(pattern)


def compute_replacements(
    original: tuple[str, ...], chunks: tuple[UpdateChunk, ...]
) -> tuple[Replacement, ...] | None:
    """Locate chunks in source order and return sorted, non-overlapping edits."""
    replacements: list[Replacement] = []
    cursor = 0
    for chunk in chunks:
        if chunk.change_context is not None:
            context_index = seek_sequence(
                original, (chunk.change_context,), cursor, False
            )
            if context_index is None:
                return None
            cursor = context_index + 1
        if not chunk.old_lines:
            replacements.append(Replacement(len(original), 0, chunk.new_lines))
            continue
        located = _locate_chunk(original, chunk, cursor)
        if located is None:
            return None
        start, scheduled, consumed = located
        replacements.extend(scheduled)
        cursor = start + consumed
    return tuple(sorted(replacements, key=lambda item: item.start))


def apply_update(source: str, chunks: tuple[UpdateChunk, ...]) -> str | None:
    """Apply Codex update chunks while retaining context text and line endings."""
    source_text = SourceText.parse(source)
    original = tuple(line.text for line in source_text.lines)
    replacements = compute_replacements(original, chunks)
    if replacements is None:
        return None
    return source_text.apply(replacements)
