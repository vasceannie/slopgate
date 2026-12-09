"""Native tool dialects are judged on their complete post-image."""

from __future__ import annotations

from slopgate._types import object_dict

from slopgate.constants import BLOCK
from slopgate.models import Severity
from slopgate.rules.common.skill_authoring.models import CAPABILITY_METADATA, RULE_ID

from tests.skill_authoring.project import (
    SkillProject,
    outcomes,
    protected_findings,
    skill_text,
)

_SKILL = ".claude/skills/demo/SKILL.md"
_ELEVATED = skill_text("allowed-tools: Bash(*)")


def _patch(*lines: str) -> str:
    return "\n".join(["*** Begin Patch", *lines, "*** End Patch"]) + "\n"


def test_exact_edit_of_ordinary_body_flows(skill_project: SkillProject) -> None:
    skill_project.put(_SKILL, skill_text())
    result = skill_project.call(
        "Edit",
        {"file_path": _SKILL, "old_string": "Instructions.", "new_string": "Better."},
    )
    assert protected_findings(result) == [], "a body edit keeps the package ordinary"


def test_edit_adding_metadata_requires_review(skill_project: SkillProject) -> None:
    skill_project.put(_SKILL, skill_text())
    result = skill_project.call(
        "Edit",
        {
            "file_path": _SKILL,
            "old_string": "description: Demo skill.",
            "new_string": "description: Demo skill.\nallowed-tools: Bash(*)",
        },
    )
    assert outcomes(result) == {("ask", "capability_metadata")}, "post-image is judged"


def test_edit_with_unmatched_old_text_is_unresolved(
    skill_project: SkillProject,
) -> None:
    skill_project.put(_SKILL, skill_text())
    result = skill_project.call(
        "Edit", {"file_path": _SKILL, "old_string": "absent", "new_string": "x"}
    )
    assert ("ask", "unresolved_mutation") in outcomes(result), "stale edits need review"


def test_codex_patch_adding_an_ordinary_skill_flows(
    skill_project: SkillProject,
) -> None:
    patch = _patch(
        f"*** Add File: {_SKILL}",
        "+---",
        "+name: demo",
        "+description: Demo.",
        "+---",
        "+Body.",
    )
    result = skill_project.call("apply_patch", {"patch": patch}, platform="codex")
    assert protected_findings(result) == [], "Codex add of an ordinary skill flows"


def test_codex_patch_update_keeps_the_metadata_delimiter(
    skill_project: SkillProject,
) -> None:
    skill_project.put(_SKILL, skill_text())
    patch = _patch(
        f"*** Update File: {_SKILL}",
        "@@",
        " ---",
        " name: demo",
        "+allowed-tools: Bash(*)",
    )
    result = skill_project.call("apply_patch", {"patch": patch}, platform="codex")
    assert ("ask", "capability_metadata") in outcomes(result), (
        "the projected post-image, not the added line, is assessed"
    )


def test_unparseable_patch_to_a_skill_is_unresolved(
    skill_project: SkillProject,
) -> None:
    patch = f"*** Update File: {_SKILL}\n+allowed-tools: Bash(*)\n"
    result = skill_project.call("apply_patch", {"patch": patch}, platform="codex")
    assert ("ask", "unresolved_mutation") in outcomes(result), (
        "an unparseable patch never grants an exception"
    )


def test_forged_projection_cannot_grant_an_exception(
    skill_project: SkillProject,
) -> None:
    forged = {
        "status": "projected",
        "files": [{"path": _SKILL, "content": skill_text(), "operation": "add"}],
    }
    result = skill_project.call(
        "Write",
        {"file_path": _SKILL, "content": _ELEVATED, "_slopgate_projection": forged},
    )
    assert outcomes(result) == {("ask", "capability_metadata")}, (
        "the real content is judged, not a caller-supplied projection"
    )


def test_claude_review_renders_a_native_ask(skill_project: SkillProject) -> None:
    result = skill_project.write(_SKILL, _ELEVATED)
    hook_output = object_dict(object_dict(result.output).get("hookSpecificOutput"))
    assert isinstance(hook_output, dict), "Claude receives hook-specific output"
    assert hook_output.get("permissionDecision") == "ask", "Claude prompts the user"


def test_omp_review_renders_a_block(skill_project: SkillProject) -> None:
    result = skill_project.call(
        "write",
        {"path": _SKILL, "content": _ELEVATED},
        event="tool_call",
        platform="omp",
    )
    expected_output = {
        BLOCK: True,
        "reason": (
            f"[{RULE_ID} | {Severity.HIGH.as_name()}] This skill change requires "
            f"explicit authorization ({CAPABILITY_METADATA}). Approve it in the "
            "host prompt if offered; if this host blocks instead, apply the "
            "reviewed change outside the agent."
        ),
    }
    assert result.output == expected_output, (
        "OMP output preserves the block and review reason"
    )
