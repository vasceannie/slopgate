"""Direct behavior tests for native patch and source-text models."""

from __future__ import annotations

from slopgate.rules.common.skill_authoring.patches.envelope import (
    AddHunk,
    DeleteHunk,
    UpdateHunk,
    parse_apply_patch,
)
from slopgate.rules.common.skill_authoring.patches.native_update import (
    UpdateChunk,
    compute_replacements,
)
from slopgate.rules.common.skill_authoring.patches.text import (
    BOM,
    Replacement,
    SourceLine,
    SourceText,
)

_FILE = "demo.txt"


def test_apply_patch_add_returns_complete_file_content() -> None:
    patch = "\n".join(
        ["*** Begin Patch", f"*** Add File: {_FILE}", "+body", "*** End Patch"]
    )
    hunks = parse_apply_patch(patch)
    assert hunks == (AddHunk(_FILE, "body\n"),), "add hunk retains its post-image"


def test_apply_patch_delete_returns_a_file_deletion() -> None:
    patch = "\n".join(["*** Begin Patch", f"*** Delete File: {_FILE}", "*** End Patch"])
    hunks = parse_apply_patch(patch)
    assert hunks == (DeleteHunk(_FILE),), "delete hunk retains the deleted path"


def test_apply_patch_update_preserves_change_chunk_lines() -> None:
    patch = "\n".join(
        [
            "*** Begin Patch",
            f"*** Update File: {_FILE}",
            "@@",
            "-old",
            "+new",
            "*** End Patch",
        ]
    )
    hunks = parse_apply_patch(patch)
    expected = (
        UpdateHunk(_FILE, None, (UpdateChunk(None, ("old",), ("new",), (), False),)),
    )
    assert hunks == expected, "update hunk preserves its old and new lines"


def test_compute_replacements_schedules_only_changed_lines() -> None:
    chunk = UpdateChunk(
        None,
        ("before", "old", "after"),
        ("before", "new", "after"),
        ((0, 0), (2, 2)),
        False,
    )
    replacements = compute_replacements(("before", "old", "after"), (chunk,))
    expected = (Replacement(1, 1, ("new",)),)
    assert replacements == expected, "unchanged context lines are not rewritten"


def test_source_text_retains_bom_and_each_line_ending() -> None:
    source = SourceText.parse(f"{BOM}first\r\nsecond\n")
    expected = (SourceLine("first", "\r\n"), SourceLine("second", "\n"))
    assert source.lines == expected, "source lines keep their original endings"
    assert source.has_bom == bool(BOM), "source text retains its byte-order mark"
