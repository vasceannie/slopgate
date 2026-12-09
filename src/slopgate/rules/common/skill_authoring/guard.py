"""Always-on guard for the operator-only skill-authoring opt-in."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typing_extensions import override

from slopgate.constants import PERMISSION_REQUEST, PRE_TOOL_USE
from slopgate.models import RuleFinding
from slopgate.rules.base import Rule

from .models import OPERATOR_GUARD_RULE_ID, OPERATOR_GUARD_TITLE, operator_guard_finding
from .shell import operator_invocation

if TYPE_CHECKING:
    from slopgate.context import HookContext


def operator_command_findings(ctx: HookContext) -> tuple[RuleFinding, ...]:
    """Deny agent invocation of the operator-only opt-in, whatever else is enabled."""
    if not operator_invocation(ctx.shell_command or ctx.bash_command):
        return ()
    return (operator_guard_finding(),)


class OperatorConfigGuardRule(Rule):
    """Deny agent invocation of ``config allow-skill-directories``.

    Enabling safe skill authoring is a global trust decision. No repository
    switch, event filter, surface action, or severity override applies here.
    """

    rule_id: str = OPERATOR_GUARD_RULE_ID
    title: str = OPERATOR_GUARD_TITLE
    events: tuple[str, ...] = (PRE_TOOL_USE, PERMISSION_REQUEST)
    disableable: bool = False

    @override
    def evaluate(self, ctx: HookContext) -> list[RuleFinding]:
        return list(operator_command_findings(ctx))
