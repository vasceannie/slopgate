"""Direct behavior tests for skill-authoring policy APIs."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from slopgate._types import ObjectDict
from slopgate.context import HookContext

from slopgate.constants import (
    ASK,
    DENY,
    METADATA_COMMAND,
    METADATA_CONTENT,
    METADATA_PATH,
    METADATA_SLOPGATE,
    TOOL_WRITE,
)
from slopgate.rules.common.skill_authoring.assess import assess_skill_authoring
from slopgate.rules.common.skill_authoring.guard import (
    OperatorConfigGuardRule,
    operator_command_findings,
)
from slopgate.rules.common.skill_authoring.models import (
    CAPABILITY_METADATA,
    OPERATOR_GUARD_RULE_ID,
    PATH_ESCAPE,
    POLICY_CONFIGURATION,
    PROJECT_SCOPE,
    RESOLVED_PATH_KEY,
    SKILL_REASON_KEY,
    SKILL_SCOPE_KEY,
    SkillAuthoringAssessment,
    decision_for_reason,
    skill_finding,
)
from tests.skill_authoring.project import SkillProject
from tests.skill_authoring.project import skill_text

_ContextBuilder = Callable[[str, ObjectDict], HookContext]
_SKILL = ".claude/skills/demo/SKILL.md"
_BASH_TOOL = "Bash"
_OPERATOR_COMMAND = f"{METADATA_SLOPGATE} config allow-skill-directories"


def test_assessment_exempts_an_ordinary_project_skill(
    skill_project: SkillProject,
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(
        TOOL_WRITE,
        {METADATA_PATH: _SKILL, METADATA_CONTENT: skill_text()},
    )
    assessment = assess_skill_authoring(context)
    expected_paths = frozenset({_SKILL, str(skill_project.root / _SKILL)})
    assert assessment.findings == (), "ordinary project content needs no review"
    assert assessment.exempt_paths == expected_paths, "the assessed path is exempted"


def test_operator_command_findings_deny_the_opt_in(
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(_BASH_TOOL, {METADATA_COMMAND: _OPERATOR_COMMAND})
    findings = operator_command_findings(context)
    assert len(findings) == 1, "operator opt-in receives one guard finding"
    assert findings[0].decision == DENY, "agents cannot grant this permission"
    assert findings[0].metadata[SKILL_REASON_KEY] == POLICY_CONFIGURATION, (
        "the finding identifies protected configuration"
    )


def test_operator_guard_rule_uses_the_command_finding(
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(_BASH_TOOL, {METADATA_COMMAND: _OPERATOR_COMMAND})
    findings = OperatorConfigGuardRule().evaluate(context)
    assert len(findings) == 1, "the guard reports the operator-only command"
    assert findings[0].rule_id == OPERATOR_GUARD_RULE_ID, (
        "the guard reports under its own id, outside protected-path overrides"
    )
    assert findings[0].decision == DENY, "the operator-only command is denied"


@pytest.mark.parametrize(
    ("reason", "expected"),
    [(PATH_ESCAPE, DENY), (CAPABILITY_METADATA, ASK)],
    ids=["escape-denied", "metadata-reviewed"],
)
def test_decision_for_reason_distinguishes_deny_from_review(
    reason: str, expected: str
) -> None:
    assert decision_for_reason(reason) == expected, (
        "reason policy maps to host decision"
    )


def test_assessment_model_preserves_paths_and_findings() -> None:
    finding = skill_finding(CAPABILITY_METADATA)
    assessment = SkillAuthoringAssessment(frozenset({_SKILL}), (finding,))
    assert assessment.exempt_paths == frozenset({_SKILL}), (
        "path exemptions are immutable"
    )
    assert assessment.findings == (finding,), "assessment retains its review finding"


def test_skill_finding_emits_scope_and_resolved_path() -> None:
    resolved = "/workspace/project/.claude/skills/demo/SKILL.md"
    finding = skill_finding(
        CAPABILITY_METADATA,
        path_value=_SKILL,
        resolved_path=resolved,
        scope=PROJECT_SCOPE,
    )
    expected = {
        SKILL_REASON_KEY: CAPABILITY_METADATA,
        METADATA_PATH: _SKILL,
        RESOLVED_PATH_KEY: resolved,
        SKILL_SCOPE_KEY: PROJECT_SCOPE,
    }
    assert finding.metadata == expected, "finding metadata records known path scope"
    assert finding.decision == ASK, "capability changes require host authorization"
