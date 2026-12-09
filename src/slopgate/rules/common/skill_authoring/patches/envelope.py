"""Parse native apply-patch sections while retaining Codex update semantics."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Final

from slopgate.adapters.opencode_projection.models import (
    OPERATION_ADD,
    OPERATION_DELETE,
    PatchSection,
)
from slopgate.adapters.opencode_projection.patch import parse_patch, section_content
from slopgate.util import logger

from .native_update import UpdateChunk

_EOF_MARKER: Final = "*** End of File"
_CONTEXT_MARKER: Final = "@@"
_CONTEXT_PREFIX: Final = "@@ "
_ADD: Final = OPERATION_ADD
_DELETE: Final = OPERATION_DELETE


@dataclass(frozen=True, slots=True)
class AddHunk:
    path: str
    content: str


@dataclass(frozen=True, slots=True)
class DeleteHunk:
    path: str


@dataclass(frozen=True, slots=True)
class UpdateHunk:
    path: str
    move_to: str | None
    chunks: tuple[UpdateChunk, ...]


Hunk = AddHunk | DeleteHunk | UpdateHunk


@dataclass(slots=True)
class _ChunkBuilder:
    change_context: str | None = None
    old_lines: list[str] = field(default_factory=list)
    new_lines: list[str] = field(default_factory=list)
    context_line_indices: list[tuple[int, int]] = field(default_factory=list)
    is_end_of_file: bool = False

    def add_context(self, text: str) -> None:
        self.context_line_indices.append((len(self.old_lines), len(self.new_lines)))
        self.old_lines.append(text)
        self.new_lines.append(text)


def _empty_chunk(chunk: _ChunkBuilder) -> bool:
    return not chunk.old_lines and not chunk.new_lines


def _context_marker(chunks: list[_ChunkBuilder], marker: str) -> bool | None:
    if marker != _CONTEXT_MARKER and not marker.startswith(_CONTEXT_PREFIX):
        return None
    if chunks and _empty_chunk(chunks[-1]):
        return False
    chunk = _ChunkBuilder()
    if marker != _CONTEXT_MARKER:
        chunk.change_context = marker[len(_CONTEXT_PREFIX) :]
    chunks.append(chunk)
    return True


def _eof_marker(chunks: list[_ChunkBuilder], marker: str) -> bool | None:
    if marker != _EOF_MARKER:
        return None
    if not chunks or _empty_chunk(chunks[-1]):
        return False
    chunks[-1].is_end_of_file = True
    return True


def _after_eof(chunks: list[_ChunkBuilder], marker: str) -> bool | None:
    if not chunks or not chunks[-1].is_end_of_file:
        return None
    if not marker:
        return True
    if marker == _CONTEXT_MARKER or marker.startswith(_CONTEXT_PREFIX):
        return None
    return False


def _consume_chunk_control(chunks: list[_ChunkBuilder], marker: str) -> bool | None:
    logger.debug("Codex apply-patch chunk marker assessed")
    for handler in (_after_eof, _eof_marker, _context_marker):
        result = handler(chunks, marker)
        if result is not None:
            return result
    return None


def _append_chunk_line(chunk: _ChunkBuilder, line: str) -> bool:
    logger.debug("Codex apply-patch content line assessed")
    if not line or line.startswith(" "):
        chunk.add_context(line[1:] if line else "")
        return True
    if line.startswith("+"):
        chunk.new_lines.append(line[1:])
        return True
    if line.startswith("-"):
        chunk.old_lines.append(line[1:])
        return True
    return False


def _parse_update_chunks(lines: tuple[str, ...]) -> tuple[UpdateChunk, ...] | None:
    logger.debug("Codex-native update chunks parsed", line_count=len(lines))
    chunks: list[_ChunkBuilder] = []
    for line in lines:
        handled = _consume_chunk_control(chunks, line.rstrip())
        if handled is False:
            return None
        if handled:
            continue
        if not chunks:
            chunks.append(_ChunkBuilder())
        if not _append_chunk_line(chunks[-1], line):
            return None
    if not chunks or _empty_chunk(chunks[-1]):
        return None
    return tuple(
        UpdateChunk(
            chunk.change_context,
            tuple(chunk.old_lines),
            tuple(chunk.new_lines),
            tuple(chunk.context_line_indices),
            chunk.is_end_of_file,
        )
        for chunk in chunks
    )


def _parse_section(section: PatchSection) -> Hunk | None:
    logger.debug("Apply-patch section assessed", operation=section.operation)
    if section.operation == _ADD:
        content = section_content(section, "")
        return AddHunk(section.path, content) if content is not None else None
    if section.operation == _DELETE:
        if section_content(section, "") is None:
            return None
        return DeleteHunk(section.path)
    chunks = _parse_update_chunks(section.lines)
    if chunks is None:
        return None
    return UpdateHunk(section.path, section.move_to, chunks)


def parse_apply_patch(text: str) -> tuple[Hunk, ...] | None:
    """Return ordered file hunks, or ``None`` when parsing is unresolved."""
    sections = parse_patch(text)
    if sections is None:
        return None
    hunks: list[Hunk] = []
    for section in sections:
        hunk = _parse_section(section)
        if hunk is None:
            return None
        hunks.append(hunk)
    return tuple(hunks) or None
