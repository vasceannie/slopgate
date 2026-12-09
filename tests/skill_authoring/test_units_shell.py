"""Direct behavior tests for shell command and effect parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from slopgate.constants import INSTALL_SCOPE_USER, METADATA_SLOPGATE, PLATFORM_CLAUDE
from slopgate.rules.common.skill_authoring.models import GLOBAL_SKILL_SCOPE
from slopgate.rules.common.skill_authoring.shell.commands import (
    operator_invocation,
    plugin_entrypoint,
    plugin_scope,
)
from slopgate.rules.common.skill_authoring.shell.effects import parse_shell_effects
from slopgate.rules.common.skill_authoring.shell.models import ShellEffect
from slopgate.rules.common.skill_authoring.shell.tokens import shell_segments

_OPERATOR_COMMAND = f"{METADATA_SLOPGATE} config allow-skill-directories"
_CLAUDE_INSTALL = f"{PLATFORM_CLAUDE} plugin install demo"


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        (f"uvx {_OPERATOR_COMMAND}", True),
        (f"echo {_OPERATOR_COMMAND}", False),
    ],
    ids=["wrapped-command", "quoted-example-position"],
)
def test_operator_invocation_checks_command_position(
    command: str, expected: bool
) -> None:
    assert operator_invocation(command) == expected, (
        "only executable command positions count"
    )


def test_plugin_entrypoint_recognizes_marketplace_mutations() -> None:
    command = f"{PLATFORM_CLAUDE} plugin marketplace add source"
    result = plugin_entrypoint(command)
    expected = True
    assert result == expected, "marketplace changes require review"


def test_plugin_scope_maps_user_scope_to_global() -> None:
    command = f"{_CLAUDE_INSTALL} --scope {INSTALL_SCOPE_USER}"
    assert plugin_scope(command) == GLOBAL_SKILL_SCOPE, "user scope is global"


def test_shell_segments_unwraps_uv_run() -> None:
    command = f"uv run {_OPERATOR_COMMAND}"
    assert shell_segments(command) == [
        [METADATA_SLOPGATE, "config", "allow-skill-directories"]
    ], "wrapped commands are exposed as their executable segments"


@pytest.mark.parametrize(
    ("command", "expected"),
    [
        ("rm -r old 2>&1 | sh", [["rm", "-r", "old"], ["sh"]]),
        ("rm old >/dev/null 2>err.log", [["rm", "old"]]),
        ("cat <<EOF >out\nbody\nEOF", [["cat"]]),
        ("rm 'a 2>b'", [["rm", "a 2>b"]]),
    ],
    ids=["fd-duplication", "write-targets", "heredoc", "quoted"],
)
def test_shell_segments_drop_redirections(
    command: str, expected: list[list[str]]
) -> None:
    assert shell_segments(command) == expected, (
        "redirection operators and targets are never command operands"
    )


def test_shell_effect_parser_resolves_symbolic_link_roles(tmp_path: Path) -> None:
    target = tmp_path / "source"
    link = tmp_path / "link"
    effects, unresolved = parse_shell_effects(f"ln -s {target} {link}", tmp_path)
    expected = (ShellEffect("link", str(link), str(target), symbolic=True),)
    expected_unresolved = False
    assert effects == expected, "ln operands preserve target and link roles"
    assert unresolved == expected_unresolved, "literal link operands are resolvable"
