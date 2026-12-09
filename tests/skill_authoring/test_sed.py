"""sed scripts that write or execute are neither read-only nor invisible."""

from __future__ import annotations

import pytest
from hypothesis import given, settings, strategies

from slopgate.util.payloads import sed_effects, shell_tokens
from slopgate.util.payloads._sed import SedEffects, sed_is_read_only
from tests.skill_authoring.project import SkillProject, outcomes, protected_findings

_SETTINGS = ".claude/settings.json"


@pytest.mark.parametrize(
    "command",
    [
        f"sed -n 's/x/y/w {_SETTINGS}' README.md",
        f"sed -n '1w {_SETTINGS}' README.md",
        f"sed -n -e p -e 'W {_SETTINGS}' README.md",
        f"sed -n '1e cp evil.json {_SETTINGS}' README.md",
        "sed -n 's/.*/cp evil.json .claude\\/settings.json/e' README.md",
        f"sed -n '/x/{{e cp evil.json {_SETTINGS}\n}}' README.md",
        f"sed -n ':a;1w {_SETTINGS}' README.md",
        f"sed -n 'ba;e cp evil.json {_SETTINGS}' README.md",
    ],
    ids=[
        "s-w-flag",
        "w-command",
        "W-command",
        "e-command",
        "s-e-flag",
        "e-in-block",
        "w-after-label",
        "e-after-branch",
    ],
)
def test_sed_targets_inside_the_script_are_protected(
    skill_project: SkillProject, command: str
) -> None:
    skill_project.configure(enabled=False)
    result = skill_project.bash(command)
    assert ("deny", None) in outcomes(result), (
        "a protected path named inside a sed script is still protected"
    )


@pytest.mark.parametrize(
    "command",
    [
        "sed -n '1e' README.md",
        "sed -n 's/.*/&/e' README.md",
        "sed -n -f script.sed README.md",
        "sed -n --file=script.sed README.md",
        "sed -ne '$e' README.md",
    ],
    ids=["bare-e", "s-e-from-input", "script-file", "long-script-file", "cluster"],
)
def test_sed_execution_with_unknown_effects_requires_review(
    skill_project: SkillProject, command: str
) -> None:
    skill_project.configure(enabled=False)
    result = skill_project.bash(command)
    assert ("ask", None) in outcomes(result), (
        "a command sed builds at runtime cannot be checked, so it is reviewed"
    )


def test_sed_execution_review_abstains_on_permission_request(
    skill_project: SkillProject,
) -> None:
    result = skill_project.call(
        "Bash", {"command": "sed -n '1e' README.md"}, event="PermissionRequest"
    )
    assert "ask" not in {decision for decision, _ in outcomes(result)}, (
        "the native permission prompt decides; Slopgate never emits ask there"
    )


@pytest.mark.parametrize(
    "command",
    [
        "sed -n '/error/p' README.md",
        "sed -n 's/east/west/gp' README.md",
        "sed -n --sandbox '1e id' README.md",
        "sed -n '1r README.md' NOTES.md",
    ],
    ids=["print", "s-with-e-in-pattern", "sandbox", "read-file"],
)
def test_print_only_sed_stays_unflagged(
    skill_project: SkillProject, command: str
) -> None:
    result = skill_project.bash(command)
    assert protected_findings(result) == [], "quiet inspection is not a mutation"


_WORD = strategies.text(alphabet="abcdxyz", min_size=1, max_size=6)


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("sed -n '1,20p' notes.md", True),
        ("sed -n --sandbox '1e id' notes.md", True),
        ("sed '1,20p' notes.md", False),
        ("sed -ni 's/a/b/p' notes.md", False),
        ("sed -n -i.bak p notes.md", False),
        ("sed -n --in-place p notes.md", False),
        ("sed -n -f script.sed notes.md", False),
        ("sed -n '1e id' notes.md", False),
        ("sed -n 's/a/b/w out' notes.md", False),
        ("ls notes.md", False),
        ("sed -n ':a; e touch pwn' notes.md", False),
        ("sed -n 'tdone;w out' notes.md", False),
        ("sed -n ':a;N;$!ba;p' notes.md", True),
    ],
    ids=[
        "quiet-print",
        "sandboxed-execute",
        "not-quiet",
        "clustered-in-place",
        "in-place-suffix",
        "long-in-place",
        "script-file",
        "execute",
        "write-flag",
        "no-sed",
        "execute-after-label",
        "write-after-branch",
        "label-loop-print",
    ],
)
def test_sed_is_read_only_only_for_quiet_inspection(
    command: str, expected: bool
) -> None:
    assert sed_is_read_only(shell_tokens(command)) is expected, (
        "only quiet, non-editing, non-executing, non-writing sed reads"
    )


def test_sed_effects_collect_every_script() -> None:
    command = "sed -n -e 'w a.out' -e '2e touch b.txt' --expression='s/x/y/w c.out' f"
    assert sed_effects(shell_tokens(command)) == SedEffects(
        ("a.out", "c.out"), ("touch b.txt",), executes=True
    ), "writes and commands from every -e script are reported"


@settings(max_examples=25)
@given(target=_WORD, pattern=_WORD, replacement=_WORD)
def test_sed_effects_report_written_files(
    target: str, pattern: str, replacement: str
) -> None:
    command = f"sed -n 's/{pattern}/{replacement}/w {target}.out' input.txt"
    assert sed_effects(shell_tokens(command)).write_paths == (f"{target}.out",), (
        "the s///w target is the file sed writes"
    )


@settings(max_examples=25)
@given(pattern=_WORD)
def test_print_scripts_have_no_effects(pattern: str) -> None:
    command = f"sed -n '/{pattern}/p' input.txt"
    effects = sed_effects(shell_tokens(command))
    assert (effects.write_paths, effects.commands, effects.executes) == (
        (),
        (),
        False,
    ), "address-and-print scripts neither write nor execute"
