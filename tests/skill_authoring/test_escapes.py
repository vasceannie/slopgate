"""Skill paths never release control-plane files."""

from __future__ import annotations

import pytest

from tests.skill_authoring.project import (
    SkillProject,
    outcomes,
    skill_text,
)


@pytest.mark.parametrize(
    "target",
    [
        ".claude/skills/demo/../../settings.json",
        ".claude/skills/demo/../../hooks/pre.sh",
        "../outside/.claude/skills/demo/SKILL.md",
    ],
    ids=["settings", "hooks", "other-checkout"],
)
def test_traversal_out_of_the_skill_root_is_not_released(
    skill_project: SkillProject, target: str
) -> None:
    result = skill_project.write(target, skill_text())
    assert ("deny", "path_escape") in outcomes(result), (
        "traversal out of the skill root is a hard path escape"
    )


def test_symlink_alias_to_settings_is_denied(skill_project: SkillProject) -> None:
    skills = skill_project.root / ".claude" / "skills"
    skills.mkdir(parents=True)
    (skills / "alias").symlink_to(skill_project.root / ".claude")
    result = skill_project.write(".claude/skills/alias/settings.json", "{}\n")
    assert ("deny", "path_escape") in outcomes(result), (
        "a link out of the root is denied"
    )


def test_mixed_request_is_denied_as_a_whole(skill_project: SkillProject) -> None:
    result = skill_project.call(
        "MultiEdit",
        {
            "edits": [
                {"file_path": ".claude/skills/demo/SKILL.md", "content": skill_text()},
                {"file_path": ".claude/settings.json", "content": "{}\n"},
            ]
        },
    )
    assert "deny" in {decision for decision, _ in outcomes(result)}, (
        "one protected control file denies the entire request"
    )


@pytest.mark.parametrize("target", [".claude/settings.json", ".claude/hooks/pre.sh"])
def test_control_plane_stays_denied_with_opt_in(
    skill_project: SkillProject, target: str
) -> None:
    result = skill_project.write(target, "{}\n")
    assert ("deny", None) in outcomes(result), "opt-in never releases settings or hooks"


@pytest.mark.parametrize("target", ["locked", "alias"], ids=["direct", "symlink"])
def test_custom_specific_protection_still_wins(
    skill_project: SkillProject, target: str
) -> None:
    skill_project.pin_skill("locked", alias="alias")
    result = skill_project.write(f".claude/skills/{target}/SKILL.md", skill_text())
    assert ("deny", None) in outcomes(result), (
        "an operator-pinned skill stays protected, also through a linked alias"
    )


def test_project_link_into_a_pinned_skill_is_denied(
    skill_project: SkillProject,
) -> None:
    skill_project.pin_skill("locked", alias="alias")
    (skill_project.root / "pkg").symlink_to(
        skill_project.root / ".claude" / "skills" / "locked"
    )
    result = skill_project.write("pkg/SKILL.md", skill_text())
    assert ("deny", "protected_target") in outcomes(result), (
        "an unprotected spelling must not reach a specifically protected skill"
    )
