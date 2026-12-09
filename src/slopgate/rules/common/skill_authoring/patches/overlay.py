"""Filesystem-bounded overlay projection for apply-patch file hunks."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from slopgate.adapters.opencode_projection.models import (
    OPERATION_ADD,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    ProjectedFile,
    Snapshot,
)
from slopgate.adapters.opencode_projection.snapshot import read_snapshot
from slopgate.util import logger

from .envelope import AddHunk, DeleteHunk, Hunk, UpdateHunk, parse_apply_patch
from .native_update import apply_update

_ADD: Final = OPERATION_ADD
_DELETE: Final = OPERATION_DELETE
_UPDATE: Final = OPERATION_UPDATE


@dataclass(frozen=True, slots=True)
class _Preimage:
    content: str | None
    sha256: str | None


class _Overlay:
    """Current content per root-relative path, seeded lazily from disk."""

    def __init__(self, root: Path, cwd: Path) -> None:
        self._root = Path(os.path.abspath(root))
        self._cwd = Path(os.path.abspath(cwd))
        self._preimages: dict[str, _Preimage] = {}

    def _relative(self, raw: str) -> str | None:
        candidate = Path(raw)
        if not candidate.is_absolute():
            candidate = self._cwd / candidate
        absolute = Path(os.path.abspath(candidate))
        if not absolute.is_relative_to(self._root):
            return None
        relative = absolute.relative_to(self._root)
        if not relative.parts:
            return None
        return relative.as_posix()

    def _load(self, relative: str) -> _Preimage | None:
        cached = self._preimages.get(relative)
        if cached is not None:
            return cached
        snapshot = read_snapshot(self._root, relative)
        if isinstance(snapshot, Snapshot):
            preimage = _Preimage(snapshot.content, snapshot.sha256)
        elif snapshot == "missing":
            preimage = _Preimage(None, None)
        else:
            return None
        self._preimages[relative] = preimage
        return preimage

    def project(self, hunk: Hunk) -> tuple[ProjectedFile, ...] | None:
        logger.debug("Apply-patch hunk projected", hunk=type(hunk).__name__)
        source = self._source(hunk.path)
        if source is None:
            return None
        if isinstance(hunk, UpdateHunk):
            return self._update(hunk, source)
        return self._simple(hunk, source)

    def _source(self, path: str) -> tuple[str, _Preimage] | None:
        relative = self._relative(path)
        if relative is None:
            return None
        previous = self._load(relative)
        if previous is None:
            return None
        return relative, previous

    def _simple(
        self, hunk: AddHunk | DeleteHunk, source: tuple[str, _Preimage]
    ) -> tuple[ProjectedFile, ...] | None:
        relative, previous = source
        if isinstance(hunk, AddHunk):
            content = hunk.content
            operation = _ADD
        else:
            if previous.content is None:
                return None
            content = ""
            operation = _DELETE
        self._preimages[relative] = _Preimage(content, previous.sha256)
        return (ProjectedFile(relative, content, operation, previous.sha256),)

    def _update(
        self, hunk: UpdateHunk, source: tuple[str, _Preimage]
    ) -> tuple[ProjectedFile, ...] | None:
        relative, previous = source
        if previous.content is None:
            return None
        post_image = apply_update(previous.content, hunk.chunks)
        if post_image is None:
            return None
        if hunk.move_to is None:
            return self._store_update(relative, post_image, previous.sha256)
        destination = self._relative(hunk.move_to)
        if destination is None:
            return None
        if destination == relative:
            return self._store_update(relative, post_image, previous.sha256)
        return self._store_move(relative, destination, post_image, previous.sha256)

    def _store_update(
        self, relative: str, content: str, digest: str | None
    ) -> tuple[ProjectedFile, ...]:
        self._preimages[relative] = _Preimage(content, digest)
        return (ProjectedFile(relative, content, _UPDATE, digest),)

    def _store_move(
        self,
        source: str,
        destination: str,
        content: str,
        source_digest: str | None,
    ) -> tuple[ProjectedFile, ...] | None:
        destination_preimage = self._load(destination)
        if destination_preimage is None:
            return None
        self._preimages[source] = _Preimage(None, source_digest)
        self._preimages[destination] = _Preimage(content, destination_preimage.sha256)
        return (
            ProjectedFile(source, "", _DELETE, source_digest),
            ProjectedFile(destination, content, _ADD, destination_preimage.sha256),
        )


def project_apply_patch(
    patch_text: str, root: Path, cwd: Path
) -> tuple[ProjectedFile, ...] | None:
    """Project ordered Codex/OpenCode patch mutations bounded by ``root``."""
    logger.debug("Skill apply-patch projection requested")
    hunks = parse_apply_patch(patch_text)
    if hunks is None:
        return None
    overlay = _Overlay(root, cwd)
    projected: list[ProjectedFile] = []
    for hunk in hunks:
        files = overlay.project(hunk)
        if files is None:
            return None
        projected.extend(files)
    return tuple(projected)
