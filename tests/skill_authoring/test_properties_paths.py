"""Bounded properties for skill path scope and exemption helpers."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from hypothesis import given, settings, strategies

from slopgate.constants import METADATA_CONTENT, METADATA_PATH, TOOL_WRITE
from slopgate.context import build_context
from slopgate.rules.common.skill_authoring.models import (
    GLOBAL_SKILL_SCOPE,
    PROJECT_SCOPE,
)
from slopgate.rules.common.skill_authoring.paths import (
    exempt_candidates,
    non_exempt_candidates,
)
from slopgate.rules.common.skill_authoring.paths.classify import classify_path
from slopgate.rules.common.skill_authoring.paths.deletion import (
    classify_deletion,
    global_deletion,
)
from slopgate.rules.common.skill_authoring.paths.shared import (
    deletion_spellings,
    global_roots,
    is_exempt_candidate,
    pattern_allows_skill,
    root_with_pair,
)
from slopgate.rules.common.skill_authoring.paths.types import (
    PathRequest,
    SKILL_PAIRS,
    SkillPath,
)
from tests.skill_authoring.project import temporary_skill_project

_SKILL_ROOT = ".claude/skills"
_SKILL_ENTRY = "SKILL.md"
_CLAUDE_PATTERN = ".claude/"
_PROJECT_ROOT = Path("/tmp/skill-authoring-property")
_NAME = strategies.text(
    alphabet="abcdefghijklmnopqrstuvwxyz0123456789", min_size=1, max_size=8
)


@settings(max_examples=16)
@given(name=_NAME)
def test_is_exempt_candidate_accepts_the_exact_operation_spelling(name: str) -> None:
    path = f"{_SKILL_ROOT}/{name}/{_SKILL_ENTRY}"
    result = is_exempt_candidate(path, _PROJECT_ROOT, frozenset({path}))
    expected = True
    assert result == expected, "an exact path spelling matches its exemption"


@settings(max_examples=16)
@given(pair=strategies.sampled_from(tuple(sorted(SKILL_PAIRS))), name=_NAME)
def test_root_with_pair_finds_each_supported_skill_root(
    pair: tuple[str, str], name: str
) -> None:
    path = _PROJECT_ROOT / pair[0] / pair[1] / name / _SKILL_ENTRY
    expected = _PROJECT_ROOT / pair[0] / pair[1]
    assert root_with_pair(path) == expected, "supported path pairs yield their root"


@settings(max_examples=16)
@given(name=_NAME)
def test_global_deletion_keeps_personal_skill_scope(name: str) -> None:
    roots = global_roots()
    root = roots[0]
    path = root / name / _SKILL_ENTRY
    request = PathRequest(str(path), path, path.resolve(strict=False), True, False)
    result = global_deletion(request, roots, root)
    assert result is not None, "global deletion retains a personal skill classification"
    assert result.scope == GLOBAL_SKILL_SCOPE, "personal skill deletion remains global"


@settings(max_examples=16)
@given(name=_NAME)
def test_classify_path_keeps_generated_skill_writes_in_project_scope(name: str) -> None:
    path = f"{_SKILL_ROOT}/{name}/{_SKILL_ENTRY}"
    with temporary_skill_project() as project:
        context = build_context(
            project.payload(
                TOOL_WRITE,
                {METADATA_PATH: path, METADATA_CONTENT: "draft"},
            )
        )
        result = classify_path(context, path)
    assert result.kind == PROJECT_SCOPE, (
        "enrolled skill paths classify as project content"
    )
    assert result.scope == PROJECT_SCOPE, "project classification retains its scope"


@settings(max_examples=16)
@given(name=_NAME)
def test_classify_deletion_keeps_generated_project_entry_scope(name: str) -> None:
    with temporary_skill_project() as project:
        path = project.root / _SKILL_ROOT / name / _SKILL_ENTRY
        request = PathRequest(str(path), path, path.resolve(strict=False), True, False)
        result = classify_deletion(request, project.root)
    assert result.scope == PROJECT_SCOPE, (
        "ordinary entry deletion remains project-scoped"
    )


@settings(max_examples=16)
@given(name=_NAME)
def test_pattern_allows_approved_broad_skill_protection(name: str) -> None:
    path = f"{_SKILL_ROOT}/{name}/{_SKILL_ENTRY}"
    result = pattern_allows_skill(path, [_CLAUDE_PATTERN])
    expected = True
    assert result == expected, "approved broad patterns allow skill authoring"


@settings(max_examples=16)
@given(name=_NAME)
def test_pattern_rejects_a_matching_specific_protection(name: str) -> None:
    path = f"{_SKILL_ROOT}/{name}/{_SKILL_ENTRY}"
    result = pattern_allows_skill(path, [_CLAUDE_PATTERN, path])
    expected = False
    assert result == expected, "a matching specific pattern still wins"


@settings(max_examples=16)
@given(name=_NAME)
def test_exempt_candidates_cover_generated_project_paths(name: str) -> None:
    path = f"{_SKILL_ROOT}/{name}/{_SKILL_ENTRY}"
    with temporary_skill_project() as project:
        context = build_context(
            project.payload(
                TOOL_WRITE,
                {METADATA_PATH: path, METADATA_CONTENT: "draft"},
            )
        )
        covered = exempt_candidates(context, frozenset({path}))
    assert covered == {path}, "covered candidate spellings remain exempt"


@settings(max_examples=16)
@given(name=_NAME)
def test_non_exempt_candidates_retain_uncovered_project_paths(name: str) -> None:
    path = f"{_SKILL_ROOT}/{name}/{_SKILL_ENTRY}"
    with temporary_skill_project() as project:
        context = build_context(
            project.payload(
                TOOL_WRITE,
                {METADATA_PATH: path, METADATA_CONTENT: "draft"},
            )
        )
        uncovered = non_exempt_candidates(context, frozenset())
    assert uncovered == [path], "uncovered candidate spellings remain in the deny set"


@contextmanager
def _linked_skill(name: str) -> Generator[SkillPath, None, None]:
    """A deletion state for symlink ``name`` pointing at a real skill folder."""
    with TemporaryDirectory() as directory:
        root = Path(directory)
        target = root / "locked-target"
        target.mkdir()
        alias = root / name
        alias.symlink_to(target)
        yield SkillPath("project", name, alias, target, root, PROJECT_SCOPE)


@settings(max_examples=16)
@given(name=_NAME, suffix=strategies.sampled_from(("", "/", "/.")))
def test_deletion_spellings_include_a_link_target_only_when_followed(
    name: str, suffix: str
) -> None:
    with _linked_skill(name) as state:
        spellings = deletion_spellings(replace(state, path=name + suffix))
    assert (str(state.resolved) in spellings) is bool(suffix), (
        "a trailing slash follows the link and empties its target; unlinking does not"
    )
