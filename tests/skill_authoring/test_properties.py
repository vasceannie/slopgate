"""Bounded properties for projection trust and shell mutation detection."""

from __future__ import annotations

from hypothesis import given, settings, strategies

from slopgate._types import ObjectDict, object_dict
from slopgate.adapters.opencode_projection.models import PROJECTION_KEY
from slopgate.constants import (
    HOOK_EVENT_NAME_KEY,
    PLATFORM_CLAUDE,
    PLATFORM_OPENCODE,
    PRE_TOOL_USE,
)
from slopgate.engine.projection_trust import without_unadopted_projection
from slopgate.util.payloads._shell import is_mutating_shell_command

_TOOL_INPUT_KEY = "tool_input"
_FILE_PATH_KEY = "file_path"
_SKILL_FILE = "skill.md"
_OPENCODE_BEFORE_EVENT = "tool.execute.before"
_MUTATING_VERBS = (
    "chmod",
    "chown",
    "cp",
    "install",
    "ln",
    "mkdir",
    "mv",
    "rm",
    "rmdir",
    "tee",
    "touch",
    "truncate",
)
_READ_ONLY_VERBS = ("ls", "cat", "grep", "rg")
_OPERAND = strategies.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=8
)


@settings(max_examples=32)
@given(
    strategies.dictionaries(
        strategies.text(max_size=8), strategies.integers(), max_size=6
    )
)
def test_untrusted_projection_cleanup_is_idempotent(
    projection: dict[str, int],
) -> None:
    normalized: ObjectDict = {
        _TOOL_INPUT_KEY: {
            _FILE_PATH_KEY: _SKILL_FILE,
            PROJECTION_KEY: projection,
        }
    }
    raw: ObjectDict = {HOOK_EVENT_NAME_KEY: PRE_TOOL_USE}
    first = without_unadopted_projection(PLATFORM_CLAUDE, raw, normalized)
    second = without_unadopted_projection(PLATFORM_CLAUDE, raw, first)
    assert second == first, "removing an untrusted projection is idempotent"


@settings(max_examples=32)
@given(platform=strategies.text(max_size=16), event=strategies.text(max_size=24))
def test_projection_is_kept_only_for_opencode_pre_tool_event(
    platform: str, event: str
) -> None:
    normalized: ObjectDict = {
        _TOOL_INPUT_KEY: {
            _FILE_PATH_KEY: _SKILL_FILE,
            PROJECTION_KEY: {"status": "projected"},
        }
    }
    raw: ObjectDict = {HOOK_EVENT_NAME_KEY: event}
    result = without_unadopted_projection(platform, raw, normalized)
    has_projection = PROJECTION_KEY in object_dict(result.get(_TOOL_INPUT_KEY))
    expected = platform == PLATFORM_OPENCODE and event == _OPENCODE_BEFORE_EVENT
    assert has_projection == expected, (
        "only adapter-computed OpenCode evidence is retained"
    )


@settings(max_examples=32)
@given(
    strategies.dictionaries(
        strategies.text(max_size=8), strategies.integers(), max_size=6
    )
)
def test_projection_cleanup_does_not_mutate_input_mapping(
    projection: dict[str, int],
) -> None:
    tool_input: ObjectDict = {
        _FILE_PATH_KEY: _SKILL_FILE,
        PROJECTION_KEY: projection,
    }
    original = dict(tool_input)
    normalized: ObjectDict = {_TOOL_INPUT_KEY: tool_input}
    without_unadopted_projection(PLATFORM_CLAUDE, {}, normalized)
    assert tool_input == original, "the adapter's normalized mapping remains unchanged"
    assert PROJECTION_KEY in object_dict(normalized[_TOOL_INPUT_KEY]), (
        "the original projection is still available to its owner"
    )


@settings(max_examples=32)
@given(verb=strategies.sampled_from(_MUTATING_VERBS), operand=_OPERAND)
def test_command_position_mutators_are_detected(verb: str, operand: str) -> None:
    actual = is_mutating_shell_command(f"{verb} {operand}")
    expected = True
    assert actual == expected, "mutating command-position verbs are detected"


@settings(max_examples=32)
@given(verb=strategies.sampled_from(_READ_ONLY_VERBS), operand=_OPERAND)
def test_read_only_command_position_verbs_are_not_mutating(
    verb: str, operand: str
) -> None:
    actual = is_mutating_shell_command(f"{verb} {operand}")
    expected = False
    assert actual == expected, "read-only commands alone are not mutations"
