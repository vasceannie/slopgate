"""A projection is trusted only when the OpenCode adapter computed it."""

from __future__ import annotations

import pytest

from slopgate._types import ObjectDict, object_dict
from slopgate.adapters.opencode_projection.models import PROJECTION_KEY
from slopgate.engine.projection_trust import without_unadopted_projection

_FORGED: ObjectDict = {"status": "projected", "files": []}


def _normalized() -> ObjectDict:
    return {"tool_input": {"file_path": "a.md", PROJECTION_KEY: _FORGED}}


@pytest.mark.parametrize(
    ("platform", "event"),
    [
        ("claude", "PreToolUse"),
        ("codex", "PreToolUse"),
        ("omp", "tool_call"),
        ("opencode", "tool.execute.after"),
        ("opencode", "permission.asked"),
    ],
)
def test_forged_projection_is_removed(platform: str, event: str) -> None:
    cleaned = without_unadopted_projection(
        platform, {"hook_event_name": event}, _normalized()
    )
    assert cleaned["tool_input"] == {"file_path": "a.md"}, (
        "a caller-supplied projection must never reach rules as trusted evidence"
    )


def test_adapter_computed_projection_is_kept() -> None:
    normalized = _normalized()
    cleaned = without_unadopted_projection(
        "opencode", {"hook_event_name": "tool.execute.before"}, normalized
    )
    assert cleaned is normalized, "OpenCode's own pre-tool projection stays intact"


def test_input_without_projection_is_returned_unchanged() -> None:
    normalized: ObjectDict = {"tool_input": {"file_path": "a.md"}}
    cleaned = without_unadopted_projection("claude", {}, normalized)
    assert cleaned is normalized, "nothing to strip means no copy"


def test_stripping_does_not_mutate_the_adapter_output() -> None:
    normalized = _normalized()
    without_unadopted_projection("claude", {}, normalized)
    assert PROJECTION_KEY in object_dict(normalized["tool_input"]), (
        "the caller's mapping is untouched"
    )
