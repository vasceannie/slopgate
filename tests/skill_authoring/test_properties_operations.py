"""Bounded properties for operation normalization and native line search."""

from __future__ import annotations

from hypothesis import given, settings, strategies

from slopgate.adapters.opencode_projection.models import (
    OPERATION_ADD,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    ProjectedFile,
)
from slopgate.constants import (
    METADATA_COMMAND,
    METADATA_CONTENT,
    METADATA_PATH,
    WRITE_OPERATION,
)
from slopgate.context import HookContext, build_context
from slopgate.rules.common.skill_authoring.operations import (
    ClassifiedOperation,
    Operation,
    classify_operations,
    context_paths,
    native_operations,
    overlay_for,
    shell_operations,
)
from slopgate.rules.common.skill_authoring.patches.seek import seek_sequence
from tests.skill_authoring.project import (
    SkillProject,
    skill_text,
    temporary_skill_project,
)

_NAME = strategies.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8)
_NAMES = strategies.lists(_NAME, min_size=1, max_size=4, unique=True)
_UNPARSED = ("install -m 644 evil.md", "tee", "python3 -c pass", "dd of=x")
_KINDS = strategies.sampled_from((OPERATION_ADD, OPERATION_UPDATE, OPERATION_DELETE))


@strategies.composite
def _slices(
    draw: strategies.DrawFn,
) -> tuple[tuple[str, ...], tuple[str, ...], int]:
    """Lines, a contiguous slice of them, and where that slice starts."""
    lines = tuple(
        draw(strategies.lists(strategies.text("ab -", max_size=4), min_size=1))
    )
    start = draw(strategies.integers(0, len(lines) - 1))
    end = draw(strategies.integers(start + 1, len(lines)))
    return lines, lines[start:end], start


def _skill_path(name: str) -> str:
    return f".claude/skills/{name}/SKILL.md"


def _shell_effects(name: str, command: str) -> list[Operation]:
    """Shell operations for ``command`` in a project already holding skill ``name``."""
    with temporary_skill_project() as project:
        project.put(_skill_path(name), skill_text())
        payload = project.payload("Bash", {METADATA_COMMAND: command})
        return shell_operations(build_context(payload), command)


def _write_context(project: SkillProject, path: str) -> HookContext:
    """A native Write context for ``path``; valid only while ``project`` exists."""
    payload = project.payload("Write", {METADATA_PATH: path, METADATA_CONTENT: "x"})
    return build_context(payload)


def _classified(operations: list[Operation]) -> list[ClassifiedOperation]:
    """Classify ``operations`` while their enrolled project still exists."""
    with temporary_skill_project() as project:
        context = _write_context(project, operations[0].path)
        return classify_operations(context, operations)


def _native_target_paths(path: str) -> list[str]:
    """Assessed paths of a native Write, read while its project still exists."""
    with temporary_skill_project() as project:
        return context_paths(_write_context(project, path))


@settings(max_examples=25)
@given(case=_slices())
def test_seek_finds_the_first_exact_occurrence(
    case: tuple[tuple[str, ...], tuple[str, ...], int],
) -> None:
    lines, pattern, start = case
    found = seek_sequence(lines, pattern, 0)
    first_exact = next(
        index
        for index in range(start + 1)
        if lines[index : index + len(pattern)] == pattern
    )
    assert found == first_exact, "the exact pass wins before any relaxed pass"


@settings(max_examples=25)
@given(entries=strategies.lists(strategies.tuples(_NAME, _KINDS), max_size=6))
def test_native_operations_preserve_order_and_postimages(
    entries: list[tuple[str, str]],
) -> None:
    files = tuple(ProjectedFile(name, name, kind, None) for name, kind in entries)
    expected = [
        Operation(
            name,
            OPERATION_DELETE if kind == OPERATION_DELETE else WRITE_OPERATION,
            None if kind == OPERATION_DELETE else name,
            postimage=True,
        )
        for name, kind in entries
    ]
    assert native_operations(files) == expected, (
        "every projected file is assessed in order with its post-image"
    )


@settings(max_examples=8, deadline=None)
@given(name=_NAME)
def test_parsed_deletion_is_proven(name: str) -> None:
    operations = _shell_effects(name, f"rm {_skill_path(name)}")
    assert operations == [Operation(_skill_path(name), OPERATION_DELETE)], (
        "a fully parsed deletion is an exact, certain effect"
    )


@settings(max_examples=12, deadline=None)
@given(name=_NAME, unparsed=strategies.sampled_from(_UNPARSED))
def test_any_unparsed_segment_withdraws_certainty(name: str, unparsed: str) -> None:
    path = _skill_path(name)
    operations = _shell_effects(name, f"rm {path} && {unparsed} {path}")
    assert {operation.uncertain for operation in operations} == {True}, (
        "one unparsed segment leaves no effect proven"
    )


@settings(max_examples=12, deadline=None)
@given(names=_NAMES)
def test_classification_keeps_every_operation_in_order(names: list[str]) -> None:
    operations = [Operation(_skill_path(name), WRITE_OPERATION) for name in names]
    assert [item.operation for item in _classified(operations)] == operations, (
        "classification neither drops nor reorders operations"
    )


@settings(max_examples=12, deadline=None)
@given(names=_NAMES)
def test_overlay_contains_only_postimages(names: list[str]) -> None:
    operations = [
        Operation(_skill_path(name), WRITE_OPERATION, name, postimage=index % 2 == 0)
        for index, name in enumerate(names)
    ]
    assert set(overlay_for(_classified(operations)).values()) == set(names[::2]), (
        "only post-image operations feed the package overlay"
    )


@settings(max_examples=12, deadline=None)
@given(name=_NAME)
def test_context_paths_list_the_native_target_once(name: str) -> None:
    path = _skill_path(name)
    assert _native_target_paths(path).count(path) == 1, (
        "the native target is assessed exactly once"
    )
