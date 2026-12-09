"""Shared typed state for skill path classification."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

SKILL_PAIRS: Final = frozenset(
    {(".claude", "skills"), (".agents", "skills"), (".opencode", "skills")}
)
BROAD_SKILL_PATTERNS: Final = frozenset(
    {".claude/", "*/.claude/", ".claude/skills/", "*/.claude/skills/"}
)
SkillPathKind = Literal["none", "project", "global", "escape", "unresolved"]


@dataclass(frozen=True, slots=True)
class SkillPath:
    """Classification of one mutation path, with its containing skill root."""

    kind: SkillPathKind
    path: str
    lexical: Path
    resolved: Path | None
    root: Path | None
    scope: str | None
    multiply_linked: bool = False


@dataclass(frozen=True, slots=True)
class PathRequest:
    """One event path with lexical/resolved forms and operation roles."""

    path_value: str
    lexical: Path
    resolved: Path | None
    deletion: bool
    recursive: bool


@dataclass(frozen=True, slots=True)
class ProjectRequest:
    """Path classification under one enrolled repository root."""

    path_value: str
    lexical: Path
    resolved: Path
    enrolled: Path


@dataclass(frozen=True, slots=True)
class DeletionState:
    """Precomputed state consumed by ordered deletion checks."""

    request: PathRequest
    enrolled: Path
    root: Path | None
    ancestor: Path | None
