"""Deleting skills, skill roots, and the entries links and ``..`` resolve to."""

from __future__ import annotations

import pytest

from tests.skill_authoring.project import (
    SkillProject,
    outcomes,
    protected_findings,
    skill_text,
)

_SKILL = ".claude/skills/demo/SKILL.md"


def test_deleting_an_ordinary_skill_flows(skill_project: SkillProject) -> None:
    skill_project.put(_SKILL, skill_text())
    result = skill_project.bash("rm -r .claude/skills/demo")
    assert protected_findings(result) == [], "removing an ordinary skill is ordinary"


def test_deleting_an_elevated_skill_requires_review(
    skill_project: SkillProject,
) -> None:
    skill_project.put(_SKILL, skill_text("hooks: {}"))
    result = skill_project.bash("rm -r .claude/skills/demo")
    assert ("ask", "capability_metadata") in outcomes(result), (
        "controls are not dropped silently"
    )


@pytest.mark.parametrize(
    "command",
    [
        "rm -rf .claude/skills",
        "rm -rf .claude/skills/demo/..",
        "rm -rf .claude/skills/demo/../",
        "rm -rf .claude/skills/demo/../..",
    ],
    ids=["root", "dotdot", "dotdot-slash", "dotdot-twice"],
)
def test_deleting_the_skills_root_requires_review(
    skill_project: SkillProject, command: str
) -> None:
    skill_project.put(_SKILL, skill_text())
    result = skill_project.bash(command)
    assert protected_findings(result) != [], "the whole root is not one ordinary skill"


def test_dotdot_into_a_sibling_skill_deletes_only_that_skill(
    skill_project: SkillProject,
) -> None:
    skill_project.put(_SKILL, skill_text())
    skill_project.put(".claude/skills/other/SKILL.md", skill_text())
    result = skill_project.bash("rm -r .claude/skills/demo/../other")
    assert protected_findings(result) == [], "the effective entry is the sibling skill"


@pytest.mark.parametrize(
    "command",
    [
        "rmdir -p .claude/skills/demo/empty",
        "rmdir --parents .claude/skills/demo/empty",
        "rmdir -vp .claude/skills/demo/empty",
    ],
    ids=["short", "long", "clustered"],
)
@pytest.mark.parametrize("chain", ["empty", "stops-at-skill"])
def test_rmdir_parents_is_reviewed_at_the_skills_root(
    skill_project: SkillProject, command: str, chain: str
) -> None:
    """An empty chain really removes ``.claude/skills`` and ``.claude``.

    Whether a nonempty ancestor stops the walk is only known when it runs, so
    every lexical ancestor is assessed, a deliberately conservative review.
    """
    (skill_project.root / ".claude" / "skills" / "demo" / "empty").mkdir(parents=True)
    if chain == "stops-at-skill":
        skill_project.put(_SKILL, skill_text())
    result = skill_project.bash(command)
    assert protected_findings(result) != [], "removing parents can reach the root"


def test_plain_rmdir_of_an_empty_skill_folder_flows(
    skill_project: SkillProject,
) -> None:
    skill_project.put(_SKILL, skill_text())
    (skill_project.root / ".claude" / "skills" / "demo" / "empty").mkdir()
    result = skill_project.bash("rmdir .claude/skills/demo/empty")
    assert protected_findings(result) == [], "without -p only the leaf is removed"


@pytest.mark.parametrize(
    "command",
    [
        "rm .claude/skills/alias/../settings.json",
        "rm -rf .claude/skills/alias/..",
    ],
    ids=["sibling-of-link-target", "parent-of-link-target"],
)
def test_dotdot_after_a_linked_parent_follows_the_link(
    skill_project: SkillProject, command: str
) -> None:
    """``..`` applies after the link, so these remove ``.claude`` entries."""
    hooks = skill_project.root / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    skill_project.put(".claude/settings.json", "{}\n")
    skills = skill_project.root / ".claude" / "skills"
    skills.mkdir()
    (skills / "alias").symlink_to(hooks)
    result = skill_project.bash(command)
    assert "deny" in {decision for decision, _ in outcomes(result)}, (
        "the physical target is a protected control-plane entry"
    )


def test_unlinking_a_skill_link_keeps_its_target(skill_project: SkillProject) -> None:
    skill_project.put(".claude/skills/real/SKILL.md", skill_text())
    (skill_project.root / ".claude" / "skills" / "alias").symlink_to(
        skill_project.root / ".claude" / "skills" / "real"
    )
    result = skill_project.bash("rm .claude/skills/alias")
    assert protected_findings(result) == [], (
        "unlinking the entry is an ordinary deletion of the link only"
    )


@pytest.mark.parametrize(
    "command",
    ["rm -rf .claude/skills/alias/", "rm -rf .claude/skills/alias/."],
    ids=["trailing-slash", "trailing-dot"],
)
def test_recursive_deletion_through_a_link_reaches_the_pinned_target(
    skill_project: SkillProject, command: str
) -> None:
    skill_project.pin_skill("locked", alias="alias")
    result = skill_project.bash(command)
    assert "deny" in {decision for decision, _ in outcomes(result)}, (
        "following the link empties the pinned skill, so its pin applies"
    )


def test_unlinking_an_alias_of_a_pinned_skill_flows(
    skill_project: SkillProject,
) -> None:
    skill_project.pin_skill("locked", alias="alias")
    result = skill_project.bash("rm .claude/skills/alias")
    assert protected_findings(result) == [], (
        "removing only the link leaves the pinned skill untouched"
    )
