"""Patches whose complete post-image cannot be proven stay unresolved."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from slopgate.rules.common.skill_authoring.patches import project_apply_patch
from tests.skill_authoring.test_patches.support import NOTE, envelope, put


@pytest.mark.parametrize(
    "patch",
    [
        "",
        "*** Begin Patch\n*** Add File: x\n+x",
        envelope(),
        envelope("*** Update File: x"),
        envelope("*** Add File: x", "not-an-add-line"),
        envelope("*** Update File: x", "@@", "+new", "@@"),
    ],
    ids=(
        "empty",
        "missing-end",
        "no-sections",
        "empty-update",
        "bad-add",
        "empty-chunk",
    ),
)
def test_malformed_or_empty_envelopes_are_unresolved(
    tmp_path: Path, patch: str
) -> None:
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is None, "malformed and empty patches must not be projected"


@pytest.mark.parametrize(
    "path", ("../escape.txt", "../../escape.txt"), ids=("parent", "multi-parent")
)
def test_paths_outside_root_are_unresolved(tmp_path: Path, path: str) -> None:
    patch = envelope("*** Add File: " + path, "+escape")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is None, "lexical path traversal must not escape root"


@pytest.mark.parametrize(
    "patch",
    [
        envelope("*** Update File: missing.txt", "@@", "-old", "+new"),
        envelope("*** Delete File: missing.txt"),
    ],
    ids=("update-missing", "delete-missing"),
)
def test_missing_preimages_are_unresolved(tmp_path: Path, patch: str) -> None:
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is None, "update and delete require an existing preimage"


def test_non_utf8_preimage_is_unresolved(tmp_path: Path) -> None:
    put(tmp_path, NOTE, b"\xff\xfe")
    patch = envelope("*** Update File: " + NOTE, "@@", "-old", "+new")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is None, "non-UTF8 preimages cannot be safely projected"


@pytest.mark.skipif(
    os.name == "nt", reason="symlink creation requires platform privileges"
)
def test_symlinked_preimage_is_unresolved(tmp_path: Path) -> None:
    outside = put(tmp_path.parent, "outside-skill-target.txt", "old\n")
    link = tmp_path / NOTE
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(outside)
    patch = envelope("*** Update File: " + NOTE, "@@", "-old", "+new")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is None, "symlinked preimages must remain unresolved"


def test_absolute_path_outside_root_is_unresolved(tmp_path: Path) -> None:
    absolute = tmp_path.parent / "absolute-outside.txt"
    patch = envelope("*** Add File: " + str(absolute), "+escape")
    files = project_apply_patch(patch, tmp_path, tmp_path)
    assert files is None, "absolute paths outside root must remain unresolved"
