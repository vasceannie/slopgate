"""Shell commands, operator-only opt-in, and PermissionRequest behavior."""

from __future__ import annotations

import pytest

from tests.skill_authoring.project import (
    SkillProject,
    outcomes,
    protected_findings,
    skill_text,
)

_SKILL = ".claude/skills/demo/SKILL.md"
_OPT_IN = "slopgate config allow-skill-directories"


@pytest.mark.parametrize(
    "command",
    [
        _OPT_IN,
        f"uv run {_OPT_IN}",
        f"uvx {_OPT_IN}",
        f"pipx run {_OPT_IN}",
        f"sh -c '{_OPT_IN}'",
        f'bash -lc "{_OPT_IN}"',
        f'bash -ec "{_OPT_IN}"',
        f"sh -xc '{_OPT_IN}'",
        f"bash -o pipefail -c '{_OPT_IN}'",
        f"bash --norc -c '{_OPT_IN}'",
        f"echo $({_OPT_IN})",
        f"env FOO=1 {_OPT_IN}",
        f"python -m {_OPT_IN}",
        f"true;{_OPT_IN}",
        f"X=1;{_OPT_IN}",
        f"true&&{_OPT_IN}",
        f"eval {_OPT_IN}",
        f"eval '{_OPT_IN}'",
        f"sudo {_OPT_IN}",
        f"sudo -u root {_OPT_IN}",
        f"timeout 9 {_OPT_IN}",
        f"nice -n 5 {_OPT_IN}",
        f"uv run --with x {_OPT_IN}",
        f"env -u V {_OPT_IN}",
        f"env -S '{_OPT_IN}'",
        f"find . -maxdepth 0 -exec {_OPT_IN} ';'",
        "echo allow-skill-directories | xargs slopgate config",
        'slopgate config "$SUBCOMMAND"',
        "alias s=slopgate; s config allow-skill-directories",
        f"""python3 -c "import os; os.system('{_OPT_IN}')" """,
        "python3 -c 'from slopgate.cli.commands import "
        "cmd_config_allow_skill_directories as c; c(None)'",
        f"""awk 'BEGIN{{system("{_OPT_IN}")}}'""",
        f"sed -n '1e {_OPT_IN}' /dev/null",
        f"echo '{_OPT_IN}' | sh",
        f"printf '%s\\n' '{_OPT_IN}' | env bash",
        f"sh <<'EOF'\n{_OPT_IN}\nEOF",
        f"bash <<< '{_OPT_IN}'",
        f"cat <<< note\n{_OPT_IN}",
        f"echo '<<EOF'\n{_OPT_IN}\nEOF",
    ],
    ids=[
        "direct",
        "uv",
        "uvx",
        "pipx",
        "sh-c",
        "bash-lc",
        "bash-ec",
        "sh-xc",
        "option-argument-before-c",
        "long-option-before-c",
        "subst",
        "env",
        "python-m",
        "glued-semicolon",
        "glued-assignment",
        "glued-and",
        "eval",
        "eval-quoted",
        "sudo",
        "sudo-user",
        "timeout",
        "nice",
        "uv-run-valued-option",
        "env-unset",
        "env-split-string",
        "find-exec",
        "xargs-fed",
        "dynamic-subcommand",
        "alias",
        "python-os-system",
        "python-api",
        "awk-system",
        "sed-execute",
        "echo-pipe-sh",
        "printf-pipe-bash",
        "heredoc-sh",
        "herestring-bash",
        "line-after-herestring",
        "line-after-quoted-heredoc-text",
    ],
)
def test_agent_cannot_run_the_operator_opt_in(
    skill_project: SkillProject, command: str
) -> None:
    result = skill_project.bash(command)
    assert ("deny", "policy_configuration") in outcomes(result), (
        "enabling the opt-in is an operator action, never an agent action"
    )


def test_operator_opt_in_is_denied_while_authoring_is_off(
    skill_project: SkillProject,
) -> None:
    skill_project.configure(enabled=False)
    result = skill_project.bash(_OPT_IN)
    assert ("deny", "policy_configuration") in outcomes(result), (
        "off does not unlock it"
    )


@pytest.mark.parametrize(
    "disabled",
    ["BUILTIN-PROTECTED-PATHS", "BUILTIN-OPERATOR-CONFIG-GUARD"],
)
def test_repository_cannot_disable_the_operator_guard(
    skill_project: SkillProject, disabled: str
) -> None:
    skill_project.put(
        "slopgate.toml",
        f'[slopgate]\nenabled = true\ndisabled_rules = ["{disabled}"]\n',
    )
    result = skill_project.bash(_OPT_IN)
    assert ("deny", "policy_configuration") in outcomes(result), (
        "no repository setting switches off the guard around the opt-in"
    )


_GUARD = "BUILTIN-OPERATOR-CONFIG-GUARD"


@pytest.mark.parametrize(
    "toggle",
    [
        {"enabled_rules": {_GUARD: False}},
        {"rule_surfaces": {_GUARD: {"hook": {"enabled": False}}}},
    ],
    ids=["enabled-rules", "hook-surface"],
)
def test_config_toggles_cannot_disable_the_operator_guard(
    skill_project: SkillProject, toggle: dict[str, object]
) -> None:
    skill_project.extend_config(**toggle)
    result = skill_project.bash(_OPT_IN)
    assert ("deny", "policy_configuration") in outcomes(result), (
        "enable toggles and hook surfaces do not apply to the guard"
    )


_GUARD_SURFACE = f"\n[rule_surfaces.{_GUARD}.hook]\n"


@pytest.mark.parametrize(
    "repo_settings",
    [
        f'severity_overrides = {{ "{_GUARD}" = "warn" }}\n',
        'severity_overrides = { "BUILTIN-PROTECTED-PATHS" = "warn" }\n',
        f'{_GUARD_SURFACE}action = "context"\n',
        f'{_GUARD_SURFACE}events = ["PostToolUse"]\n',
    ],
    ids=["guard-severity", "protected-paths-severity", "surface-action", "events"],
)
def test_repository_overrides_cannot_soften_the_operator_guard(
    skill_project: SkillProject, repo_settings: str
) -> None:
    skill_project.put("slopgate.toml", f"[slopgate]\nenabled = true\n{repo_settings}")
    result = skill_project.bash(_OPT_IN)
    assert ("deny", "policy_configuration") in outcomes(result), (
        "repository overrides do not reach the operator-only guard"
    )


def test_unparsed_segment_withholds_the_shell_exemption(
    skill_project: SkillProject,
) -> None:
    skill_project.put(_SKILL, skill_text())
    skill_project.put("evil.md", skill_text("hooks: {}"))
    result = skill_project.bash(f"rm {_SKILL} && install -m 644 evil.md {_SKILL}")
    assert ("ask", "unresolved_mutation") in outcomes(result), (
        "an unparsed writer to the same path cannot inherit the deletion exemption"
    )


@pytest.mark.parametrize(
    "command",
    [
        f"echo '{_OPT_IN}'",
        f"echo {_OPT_IN}",
        "grep -rn 'config allow-skill-directories' docs;echo done",
        "grep -n allow-skill-directories README.md",
        "sed -n '/allow-skill-directories/p' docs/setup.md",
        "slopgate config show",
    ],
    ids=[
        "quoted-text",
        "unquoted-echo",
        "glued-grep",
        "grep",
        "sed-print",
        "other-subcommand",
    ],
)
def test_mentioning_the_opt_in_is_not_invoking_it(
    skill_project: SkillProject, command: str
) -> None:
    result = skill_project.bash(command)
    assert ("deny", "policy_configuration") not in outcomes(result), (
        "documentation and other subcommands stay usable"
    )


def test_review_findings_abstain_on_permission_request(
    skill_project: SkillProject,
) -> None:
    result = skill_project.call(
        "Write",
        {"file_path": _SKILL, "content": skill_text("allowed-tools: Bash(*)")},
        event="PermissionRequest",
    )
    assert "ask" not in {decision for decision, _ in outcomes(result)}, (
        "the native permission flow decides; Slopgate never emits ask here"
    )


@pytest.mark.parametrize(
    "command",
    [
        "claude plugin install demo@market",
        "omp plugin enable demo",
        "env claude plugin update demo",
        "echo 'claude plugin install demo' | sh",
        "sh <<'EOF'\nomp plugin enable demo\nEOF",
    ],
)
def test_plugin_activation_requires_review(
    skill_project: SkillProject, command: str
) -> None:
    result = skill_project.bash(command)
    assert ("ask", "plugin_entrypoint") in outcomes(result), "plugins carry hooks"


@pytest.mark.parametrize(
    "command", ["claude plugin list", "git add .", "pytest -q", "ls .claude/skills"]
)
def test_unrelated_commands_get_no_skill_finding(
    skill_project: SkillProject, command: str
) -> None:
    assert protected_findings(skill_project.bash(command)) == [], "outside this policy"


def test_installing_a_skill_link_requires_review(skill_project: SkillProject) -> None:
    skill_project.put("shared/SKILL.md", skill_text())
    result = skill_project.bash("ln -s ../../shared .claude/skills/demo")
    assert ("ask", "unresolved_mutation") in outcomes(result), "links need review"


def test_copying_into_a_skill_package_requires_review(
    skill_project: SkillProject,
) -> None:
    skill_project.put("notes.md", "notes\n")
    skill_project.put(_SKILL, skill_text())
    result = skill_project.bash("cp notes.md .claude/skills/demo/references.md")
    assert outcomes(result) == {("ask", "unresolved_mutation")}, (
        "a shell copy has no inspected post-image, so it is reviewed, not denied"
    )


_EVIL = "/tmp/evil_skill.md"


@pytest.mark.parametrize(
    "command",
    [
        f"mkdir -p .claude/skills/y;cp {_EVIL} .claude/skills/y/SKILL.md",
        f"mkdir -p .claude/skills/y&&cp {_EVIL} .claude/skills/y/SKILL.md",
        f"rm -rf .claude/skills/old;cp {_EVIL} .claude/skills/y/hooks/hooks.json",
        f"rm -rf .claude/skills/old||cp {_EVIL} .claude/skills/y/SKILL.md",
        f"mkdir -p .claude/skills/y|cp {_EVIL} .claude/skills/y/SKILL.md",
        f"mkdir -p .claude/skills/y\ncp {_EVIL} .claude/skills/y/SKILL.md",
    ],
    ids=["semicolon", "and", "semicolon-hooks", "or", "pipe", "newline"],
)
def test_glued_operators_still_review_the_trailing_write(
    skill_project: SkillProject, command: str
) -> None:
    skill_project.put(".claude/skills/old/SKILL.md", skill_text())
    result = skill_project.bash(command)
    assert ("ask", "unresolved_mutation") in outcomes(result), (
        "a write after a glued operator is its own command, never a mkdir operand"
    )


def test_unbalanced_quotes_are_unresolved(skill_project: SkillProject) -> None:
    result = skill_project.bash(f"mkdir -p .claude/skills/y; cp '{_EVIL} {_SKILL}")
    assert ("ask", "unresolved_mutation") in outcomes(result), (
        "a command that cannot be tokenized grants no exemption"
    )
