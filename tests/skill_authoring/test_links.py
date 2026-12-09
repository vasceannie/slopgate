"""Link creation must reach protected-path checks."""

from __future__ import annotations

import pytest

from slopgate.util.payloads import is_mutating_shell_command
from tests.test_engine import (
    BashBuilder,
    assert_denied_by,
    evaluate_payload,
    finding_ids,
)


@pytest.mark.parametrize(
    "command",
    [
        "ln -s ../outside .claude/skills/x",
        "ln target link",
        "env ln -sf a b",
        "cd src && ln -s a b",
    ],
)
def test_link_commands_are_mutating(command: str) -> None:
    assert is_mutating_shell_command(command), f"{command!r} writes a directory entry"


@pytest.mark.parametrize(
    "command",
    [
        "ln -s /tmp/evil .claude/hooks/pre.sh",
        "ln -sf /tmp/evil .claude/settings.json",
    ],
)
def test_link_into_protected_path_is_denied(
    pretool_bash: BashBuilder, command: str
) -> None:
    result = evaluate_payload(pretool_bash(command))
    assert_denied_by(result, "BUILTIN-PROTECTED-PATHS")
    assert "BUILTIN-PROTECTED-PATHS" in finding_ids(result), (
        "links into protected paths must reach the protected-path rule"
    )
