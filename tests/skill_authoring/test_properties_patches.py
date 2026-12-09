"""Bounded properties for patch parsing and scheduled replacements."""

from __future__ import annotations

from hypothesis import given, settings, strategies

from slopgate.rules.common.skill_authoring.patches.envelope import (
    AddHunk,
    parse_apply_patch,
)
from slopgate.rules.common.skill_authoring.patches.native_update import (
    UpdateChunk,
    compute_replacements,
)
from slopgate.rules.common.skill_authoring.patches.text import Replacement

_TEXT = strategies.text(alphabet="abcdefghijklmnopqrstuvwxyz ", max_size=16)
_OLD_TEXT = strategies.text(
    alphabet="abcdefghijklmnopqrstuvwxyz ", min_size=1, max_size=16
)


@settings(max_examples=16)
@given(content=_TEXT)
def test_apply_patch_add_round_trips_generated_content(content: str) -> None:
    patch = "\n".join(
        [
            "*** Begin Patch",
            "*** Add File: generated.txt",
            f"+{content}",
            "*** End Patch",
        ]
    )
    hunks = parse_apply_patch(patch)
    postimage = f"{content}\n" if content else ""
    expected = (AddHunk("generated.txt", postimage),)
    assert hunks == expected, "generated add sections retain their complete post-image"


@settings(max_examples=16)
@given(old=_OLD_TEXT, new=_TEXT)
def test_compute_replacements_targets_the_exact_source_line(old: str, new: str) -> None:
    chunk = UpdateChunk(None, (old,), (new,), (), False)
    replacements = compute_replacements((old,), (chunk,))
    expected = (Replacement(0, 1, (new,)),)
    assert replacements == expected, (
        "a matched one-line chunk yields one exact replacement"
    )
