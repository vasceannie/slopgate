"""Direct behavior tests for normalizing tool calls into skill operations."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from slopgate._types import ObjectDict
from slopgate.adapters.opencode_projection.models import (
    OPERATION_DELETE,
    ProjectedFile,
)
from slopgate.constants import METADATA_COMMAND, METADATA_PATH, WRITE_OPERATION
from slopgate.context import HookContext
from slopgate.rules.common.skill_authoring.operations import (
    ClassifiedOperation,
    Operation,
    classify_operations,
    context_paths,
    native_operations,
    overlay_for,
    overlay_path,
    shell_operations,
    unknown_operations,
)
from tests.skill_authoring.project import SkillProject, skill_text

_ContextBuilder = Callable[[str, ObjectDict], HookContext]
_SKILL = ".claude/skills/demo/SKILL.md"
_BASH = "Bash"
_DELETE_SKILL = Operation(_SKILL, OPERATION_DELETE)


@pytest.mark.parametrize(
    "command",
    [f"rm {_SKILL}", f"ls .claude/skills && rm {_SKILL}"],
    ids=["deletion", "read-then-deletion"],
)
def test_fully_parsed_shell_effects_are_certain(
    skill_project: SkillProject, skill_context: _ContextBuilder, command: str
) -> None:
    skill_project.put(_SKILL, skill_text())
    context = skill_context(_BASH, {METADATA_COMMAND: command})
    assert shell_operations(context, command) == [_DELETE_SKILL], (
        "parsed mutators and proven read-only segments yield exact effects"
    )


@pytest.mark.parametrize(
    "unparsed",
    ["install -m 644 evil.md", "tee", "python3 -c pass"],
    ids=["install", "tee", "interpreter"],
)
def test_unaccounted_segment_makes_every_effect_uncertain(
    skill_project: SkillProject, skill_context: _ContextBuilder, unparsed: str
) -> None:
    skill_project.put(_SKILL, skill_text())
    command = f"rm {_SKILL} && {unparsed} {_SKILL}"
    operations = shell_operations(
        skill_context(_BASH, {METADATA_COMMAND: command}), command
    )
    assert _SKILL in {operation.path for operation in operations}, (
        "the skill path is still assessed"
    )
    assert all(operation.uncertain for operation in operations), (
        "no effect is proven once any segment escaped parsing"
    )


def test_unknown_operations_are_uncertain_writes() -> None:
    assert unknown_operations(["a", "b"]) == [
        Operation("a", WRITE_OPERATION, uncertain=True),
        Operation("b", WRITE_OPERATION, uncertain=True),
    ], "an unproven mutation never counts as reviewed content"


def test_native_operations_carry_postimages() -> None:
    files = (
        ProjectedFile(_SKILL, "body\n", "add", None),
        ProjectedFile("old.md", "", OPERATION_DELETE, "0" * 64),
    )
    assert native_operations(files) == [
        Operation(_SKILL, WRITE_OPERATION, "body\n", postimage=True),
        Operation("old.md", OPERATION_DELETE, None, postimage=True),
    ], "writes keep content; deletions carry no content"


def test_context_paths_include_the_tool_path(skill_context: _ContextBuilder) -> None:
    context = skill_context("Write", {METADATA_PATH: _SKILL, "content": "x"})
    assert _SKILL in context_paths(context), "the native target is always assessed"


def test_overlay_keeps_project_postimages_only(
    skill_project: SkillProject, skill_context: _ContextBuilder
) -> None:
    context = skill_context("Write", {METADATA_PATH: _SKILL, "content": "x"})
    classified: list[ClassifiedOperation] = classify_operations(
        context,
        [
            Operation(_SKILL, WRITE_OPERATION, "new\n", postimage=True),
            Operation("notes.md", WRITE_OPERATION, "outside\n", postimage=True),
        ],
    )
    destination = skill_project.root / _SKILL
    assert overlay_path(classified[0]) == destination, (
        "writes overlay their resolved destination"
    )
    assert overlay_for(classified) == {destination: "new\n"}, (
        "only project skill post-images feed package inspection"
    )
