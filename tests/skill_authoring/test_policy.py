"""Ordinary project skill authoring flows; permission-expanding changes do not."""

from __future__ import annotations

import pytest

from tests.skill_authoring.project import (
    SkillProject,
    outcomes,
    protected_findings,
    skill_text,
)

_ROOTS = [".claude/skills", ".agents/skills", ".opencode/skills"]


@pytest.mark.parametrize("root", _ROOTS)
def test_ordinary_project_skill_is_not_gated(
    skill_project: SkillProject, root: str
) -> None:
    result = skill_project.write(f"{root}/demo/SKILL.md", skill_text())
    assert protected_findings(result) == [], f"{root} instructions flow without review"


@pytest.mark.parametrize(
    "name", ["scripts/run.sh", "references/guide.md", "assets/a.txt"]
)
def test_supporting_files_of_an_ordinary_skill_flow(
    skill_project: SkillProject, name: str
) -> None:
    skill_project.put(".claude/skills/demo/SKILL.md", skill_text())
    result = skill_project.write(f".claude/skills/demo/{name}", "content\n")
    assert protected_findings(result) == [], "supporting files are ordinary authoring"


def test_opt_in_off_keeps_the_hard_deny(skill_project: SkillProject) -> None:
    skill_project.configure(enabled=False)
    result = skill_project.write(".claude/skills/demo/SKILL.md", skill_text())
    assert ("deny", None) in outcomes(result), "without the opt-in nothing is released"


@pytest.mark.parametrize(
    ("frontmatter", "reason"),
    [
        ("allowed-tools: Bash(*)", "capability_metadata"),
        ("hooks: {}", "capability_metadata"),
        ("unknown-extension: 1", "capability_metadata"),
    ],
    ids=["allowed-tools", "hooks", "unknown-key"],
)
def test_permission_bearing_metadata_requires_review(
    skill_project: SkillProject, frontmatter: str, reason: str
) -> None:
    result = skill_project.write(
        ".claude/skills/demo/SKILL.md", skill_text(frontmatter)
    )
    assert outcomes(result) == {("ask", reason)}, (
        "review is requested, never hard-denied"
    )


def test_injected_shell_requires_review(skill_project: SkillProject) -> None:
    body = "Current branch: !`git branch --show-current`\n"
    result = skill_project.write(".claude/skills/demo/SKILL.md", skill_text(body=body))
    assert outcomes(result) == {("ask", "injected_shell")}, (
        "injected shell needs review"
    )


@pytest.mark.parametrize(
    "target",
    [
        ".claude/skills/demo/.claude-plugin/plugin.json",
        ".claude/skills/demo/.mcp.json",
        ".claude/skills/demo/hooks/hooks.json",
    ],
)
def test_plugin_entrypoints_require_review(
    skill_project: SkillProject, target: str
) -> None:
    result = skill_project.write(target, "{}\n")
    assert outcomes(result) == {("ask", "plugin_entrypoint")}, "entrypoints need review"


def test_script_edit_in_an_elevated_package_requires_review(
    skill_project: SkillProject,
) -> None:
    skill_project.put(".claude/skills/demo/SKILL.md", skill_text("hooks: {}"))
    result = skill_project.write(".claude/skills/demo/scripts/run.sh", "echo hi\n")
    assert ("ask", "capability_metadata") in outcomes(result), (
        "an unchanged hook declaration must not make script edits ordinary"
    )


def test_global_skill_requires_review(skill_project: SkillProject) -> None:
    target = skill_project.home / ".claude" / "skills" / "demo" / "SKILL.md"
    result = skill_project.write(str(target), skill_text())
    assert outcomes(result) == {("ask", "global_scope")}, "personal skills are global"


def test_global_skill_review_survives_an_empty_protection_list(
    skill_project: SkillProject,
) -> None:
    skill_project.configure(enabled=True, protected_paths=[])
    target = skill_project.home / ".agents" / "skills" / "demo" / "SKILL.md"
    result = skill_project.write(str(target), skill_text())
    assert outcomes(result) == {("ask", "global_scope")}, (
        "no protected list, still reviewed"
    )
