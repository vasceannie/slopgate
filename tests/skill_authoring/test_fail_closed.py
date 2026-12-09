"""An assessment failure grants no exemption and keeps baseline protection."""

from __future__ import annotations

import pytest

from slopgate.rules.common.skill_authoring import operations
from tests.skill_authoring.project import SkillProject, outcomes, skill_text

_SKILL = ".claude/skills/demo/SKILL.md"
_NESTING = 5000


def _broken_classifier(*_args: object, **_kwargs: object) -> object:
    raise ValueError("classifier defect")


@pytest.mark.parametrize(
    ("relative", "content"),
    [(_SKILL, skill_text()), (".claude/settings.json", "{}\n")],
    ids=["skill", "settings"],
)
def test_assessment_defect_keeps_protected_path_denial(
    skill_project: SkillProject,
    monkeypatch: pytest.MonkeyPatch,
    relative: str,
    content: str,
) -> None:
    monkeypatch.setattr(operations, "classify_path", _broken_classifier)
    result = skill_project.write(relative, content)
    found = outcomes(result)
    assert ("deny", None) in found, "baseline protection survives the defect"
    assert ("ask", "unresolved_mutation") in found, (
        "the defect itself is reported, not swallowed"
    )


def test_pathological_frontmatter_is_unresolved_review(
    skill_project: SkillProject,
) -> None:
    nested = "[" * _NESTING + "]" * _NESTING
    result = skill_project.write(_SKILL, skill_text(f"metadata: {nested}"))
    assert ("ask", "unresolved_mutation") in outcomes(result), (
        "parser recursion limits are an unresolved mutation, not an exemption"
    )
