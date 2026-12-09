"""Direct behavior tests for skill path classification and spellings."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from slopgate._types import ObjectDict
from slopgate.constants import METADATA_CONTENT, METADATA_PATH, TOOL_WRITE
from slopgate.context import HookContext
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
    exemption_spellings,
    global_roots,
    is_exempt_candidate,
    lexical_path,
    looks_like_skill,
    multiply_linked,
    pattern_allows_skill,
    resolved_path,
    root_with_pair,
    skill_root,
    unmanaged_path,
)
from slopgate.rules.common.skill_authoring.paths.types import (
    DeletionState,
    PathRequest,
    ProjectRequest,
    SkillPath,
)
from tests.skill_authoring.project import SkillProject

_ContextBuilder = Callable[[str, ObjectDict], HookContext]
_SKILL = ".claude/skills/demo/SKILL.md"


def test_lexical_and_resolved_helpers_use_the_working_directory(tmp_path: Path) -> None:
    lexical = lexical_path("docs/file.md", tmp_path)
    resolved = resolved_path(lexical)
    assert lexical == tmp_path / "docs" / "file.md", "relative paths use cwd"
    assert resolved == lexical.resolve(strict=False), "resolution is non-strict"


def test_global_and_project_skill_roots_are_recognized(
    skill_project: SkillProject,
) -> None:
    path = skill_project.root / _SKILL
    roots = global_roots()
    project_root = root_with_pair(path)
    is_skill = looks_like_skill(path)
    assert project_root == skill_project.root / ".claude" / "skills", (
        "the enclosing supported skill root is recognized"
    )
    assert skill_root(path, skill_project.root) == project_root, (
        "only enrolled projects provide a project skill root"
    )
    expected_skill = True
    assert is_skill == expected_skill, "supported roots are recognized by shape"
    assert roots[0] == skill_project.home / ".claude" / "skills", (
        "personal Claude skills are classified before repository paths"
    )


def test_unmanaged_skill_paths_and_protection_patterns_are_classified(
    tmp_path: Path,
) -> None:
    path = tmp_path / "other" / _SKILL
    request = PathRequest(str(path), path, path.resolve(strict=False), False, False)
    unmanaged = unmanaged_path(request)
    allowed = pattern_allows_skill(_SKILL, [".claude/"])
    restricted = pattern_allows_skill(_SKILL, [".claude/", "*.md"])
    expected_allowed = True
    expected_restricted = False
    assert unmanaged.kind == GLOBAL_SKILL_SCOPE, "unenrolled skill paths are global"
    assert allowed == expected_allowed, "only an approved broad pattern can be exempted"
    assert restricted == expected_restricted, (
        "a matching specific protection still wins"
    )


def test_multiply_linked_detects_a_hard_link(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.write_text("shared", encoding="utf-8")
    linked = tmp_path / "linked"
    linked.hardlink_to(source)
    is_linked = multiply_linked(linked)
    expected = True
    assert is_linked == expected, "hard-linked content cannot be edited ordinarily"


def test_path_spellings_use_resolved_parent_and_exact_match(
    skill_project: SkillProject,
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(
        TOOL_WRITE,
        {METADATA_PATH: _SKILL, METADATA_CONTENT: "draft"},
    )
    state: SkillPath = classify_path(context, _SKILL)
    spellings = exemption_spellings(state)
    deleted = deletion_spellings(state)
    exact_match = is_exempt_candidate(_SKILL, skill_project.root, frozenset({_SKILL}))
    expected_spellings = {_SKILL, str(skill_project.root / _SKILL)}
    expected_match = True
    assert spellings == expected_spellings, (
        "exemptions include lexical and resolved paths"
    )
    assert deleted == expected_spellings, (
        "deletions resolve the parent but not the entry"
    )
    assert exact_match == expected_match, (
        "an exact mutation spelling matches its exemption"
    )


def test_candidate_helpers_partition_exempt_tool_paths(
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(
        TOOL_WRITE,
        {METADATA_PATH: _SKILL, METADATA_CONTENT: "draft"},
    )
    exempt = frozenset({_SKILL})
    assert exempt_candidates(context, exempt) == {_SKILL}, (
        "candidate partition retains covered tool paths"
    )
    assert non_exempt_candidates(context, exempt) == [], (
        "candidate partition removes only covered paths"
    )


def test_classify_path_returns_an_enrolled_project_result(
    skill_project: SkillProject,
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(
        TOOL_WRITE,
        {METADATA_PATH: _SKILL, METADATA_CONTENT: "draft"},
    )
    state = classify_path(context, _SKILL)
    lexical = skill_project.root / _SKILL
    expected = SkillPath(
        PROJECT_SCOPE,
        _SKILL,
        lexical,
        lexical.resolve(strict=False),
        skill_project.root / ".claude" / "skills",
        PROJECT_SCOPE,
        False,
    )
    assert state == expected, "classification requires an enrolled project root"


def test_deletion_classifiers_distinguish_global_and_project_skills(
    skill_project: SkillProject,
) -> None:
    roots = global_roots()
    global_path = roots[0] / "demo" / "SKILL.md"
    global_request = PathRequest(
        str(global_path), global_path, global_path.resolve(strict=False), True, False
    )
    global_state = global_deletion(global_request, roots, roots[0])
    project_path = skill_project.root / _SKILL
    project_request = PathRequest(
        str(project_path), project_path, project_path.resolve(strict=False), True, False
    )
    project_state = classify_deletion(project_request, skill_project.root)
    assert global_state is not None, "global deletion keeps its personal scope"
    assert global_state.scope == GLOBAL_SKILL_SCOPE, "personal skill deletion is global"
    assert project_state.scope == PROJECT_SCOPE, (
        "ordinary project package deletion is local"
    )


def test_path_request_models_preserve_operation_roles(tmp_path: Path) -> None:
    lexical = tmp_path / "skills" / "demo"
    request = PathRequest("demo", lexical, lexical, True, True)
    project = ProjectRequest("demo", lexical, lexical, tmp_path)
    state = DeletionState(request, tmp_path, tmp_path / "skills", lexical)
    assert (request.deletion, request.recursive) == (True, True), (
        "deletion roles remain explicit"
    )
    assert project.enrolled == tmp_path, "project requests retain enrollment"
    assert state.ancestor == lexical, "deletion checks receive the computed ancestor"
