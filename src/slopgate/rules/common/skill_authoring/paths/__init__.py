"""Public path-classification API for skill authoring."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .classify import classify_path
from .shared import (
    deletion_spellings,
    exemption_spellings,
    is_exempt_candidate,
    lexical_path,
    pattern_allows_skill,
    spellings_allow_skill,
)
from .types import SkillPath

if TYPE_CHECKING:
    from slopgate.context import HookContext


def non_exempt_candidates(ctx: HookContext, exempt: frozenset[str]) -> list[str]:
    return [
        path_value
        for path_value in ctx.candidate_paths
        if not is_exempt_candidate(path_value, ctx.cwd, exempt)
    ]


def exempt_candidates(ctx: HookContext, exempt: frozenset[str]) -> set[str]:
    """Candidate paths spelled as the tool call did that are covered by ``exempt``."""
    return {
        path_value
        for path_value in ctx.candidate_paths
        if is_exempt_candidate(path_value, ctx.cwd, exempt)
    }


__all__ = [
    "deletion_spellings",
    "exempt_candidates",
    "SkillPath",
    "classify_path",
    "exemption_spellings",
    "lexical_path",
    "non_exempt_candidates",
    "pattern_allows_skill",
    "spellings_allow_skill",
]
