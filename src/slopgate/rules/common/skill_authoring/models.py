"""Typed results and findings for skill-authoring assessment."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from slopgate._types import ObjectDict
from slopgate.constants import ASK, DENY, METADATA_PATH
from slopgate.models import RuleFinding, Severity

RULE_ID: Final = "BUILTIN-PROTECTED-PATHS"
RULE_TITLE: Final = "Protected paths"
OPERATOR_GUARD_RULE_ID: Final = "BUILTIN-OPERATOR-CONFIG-GUARD"
OPERATOR_GUARD_TITLE: Final = "Operator-only configuration guard"
GLOBAL_SCOPE: Final = "global_scope"
CAPABILITY_METADATA: Final = "capability_metadata"
PLUGIN_ENTRYPOINT: Final = "plugin_entrypoint"
INJECTED_SHELL: Final = "injected_shell"
UNRESOLVED_MUTATION: Final = "unresolved_mutation"
PATH_ESCAPE: Final = "path_escape"
POLICY_CONFIGURATION: Final = "policy_configuration"
PROTECTED_TARGET: Final = "protected_target"
SKILL_REASON_KEY: Final = "skill_reason"
RESOLVED_PATH_KEY: Final = "resolved_path"
SKILL_SCOPE_KEY: Final = "skill_scope"
PROJECT_SCOPE: Final = "project"
GLOBAL_SKILL_SCOPE: Final = "global"
DENY_REASONS: Final = frozenset({PATH_ESCAPE, POLICY_CONFIGURATION, PROTECTED_TARGET})
_MESSAGE: Final = (
    "This skill change requires explicit authorization ({reason}). Approve it in "
    "the host prompt if offered; if this host blocks instead, apply the reviewed "
    "change outside the agent."
)


@dataclass(frozen=True, slots=True)
class SkillAuthoringAssessment:
    """Project paths safe to exempt plus review/deny findings."""

    exempt_paths: frozenset[str]
    findings: tuple[RuleFinding, ...]


EMPTY_ASSESSMENT: Final = SkillAuthoringAssessment(frozenset(), ())


def decision_for_reason(reason: str) -> str:
    """Map hard safety failures to deny and all authorization reviews to ask."""
    return DENY if reason in DENY_REASONS else ASK


def skill_finding(
    reason: str,
    *,
    path_value: str | None = None,
    resolved_path: str | None = None,
    scope: str | None = None,
) -> RuleFinding:
    """Build the stable host-neutral finding emitted by the assessment."""
    metadata: ObjectDict = {SKILL_REASON_KEY: reason}
    if path_value is not None:
        metadata[METADATA_PATH] = path_value
    if resolved_path is not None:
        metadata[RESOLVED_PATH_KEY] = resolved_path
    if scope is not None:
        metadata[SKILL_SCOPE_KEY] = scope
    return RuleFinding(
        rule_id=RULE_ID,
        title=RULE_TITLE,
        severity=Severity.HIGH,
        decision=decision_for_reason(reason),
        message=_MESSAGE.format(reason=reason),
        metadata=metadata,
    )


def operator_guard_finding() -> RuleFinding:
    """Deny under the guard's own id so protected-path overrides never apply."""
    finding = skill_finding(POLICY_CONFIGURATION)
    finding.rule_id = OPERATOR_GUARD_RULE_ID
    finding.title = OPERATOR_GUARD_TITLE
    return finding
