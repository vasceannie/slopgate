from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import TYPE_CHECKING

from slopgate.models import RuleFinding

if TYPE_CHECKING:
    from slopgate.context import HookContext


class Rule(ABC):
    rule_id: str = ""
    title: str = ""
    events: tuple[str, ...] = ()
    enabled: bool
    # False for operator-owned guards: no disable switch, event filter, surface
    # action, or severity override from configuration applies to them.
    disableable: bool = True

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled

    def supports(self, event_name: str) -> bool:
        return not self.events or event_name in self.events

    @abstractmethod
    def evaluate(self, ctx: HookContext) -> list[RuleFinding]:
        raise NotImplementedError


def is_rule_enabled(ctx: HookContext, rule_id: str, default: bool = True) -> bool:
    surface = ctx.config.rule_surfaces.get(rule_id)
    if surface is not None and surface.hook.enabled is not None:
        return surface.hook.enabled
    value = ctx.config.enabled_rules.get(rule_id)
    return default if value is None else value


def join_messages(findings: Iterable[RuleFinding]) -> str:
    lines: list[str] = []
    for finding in findings:
        if finding.message:
            lines.append(
                f"[{finding.rule_id} | {finding.severity.as_name()}] {finding.message}"
            )
    return "\n".join(lines)
