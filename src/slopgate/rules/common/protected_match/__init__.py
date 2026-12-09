"""Protected-path pattern matching and its documented exemptions."""

from __future__ import annotations

from slopgate.util.payloads import path_matches_glob

__all__ = ["path_matches_any"]

_BROAD_CLAUDE_PATTERNS = frozenset({".claude/", "*/.claude/"})
_SKILL_EXEMPTABLE_PATTERNS = frozenset(
    {".claude/", "*/.claude/", ".claude/skills/", "*/.claude/skills/"}
)
_WORKTREE_MARKER = "/.claude/worktrees/"
_PLAN_MARKER = "/.claude/plans/"


def _normalize_claude_candidate_path(path_value: str) -> str:
    normalized_path = path_value.lower().replace("\\", "/")
    while normalized_path.startswith("./"):
        normalized_path = normalized_path[2:]
    return f"/{normalized_path.lstrip('/')}"


def _is_claude_plan_markdown_path(normalized_path: str) -> bool:
    if _PLAN_MARKER not in normalized_path:
        return False
    plan_name = normalized_path.rsplit(_PLAN_MARKER, 1)[1]
    return bool(plan_name) and "/" not in plan_name and plan_name.endswith(".md")


def _is_documented_claude_exception(path_value: str, normalized_pattern: str) -> bool:
    """Worktrees and single-file plan Markdown stay writable under broad `.claude/`."""
    if normalized_pattern not in _BROAD_CLAUDE_PATTERNS:
        return False
    normalized_path = _normalize_claude_candidate_path(path_value)
    return _WORKTREE_MARKER in normalized_path or _is_claude_plan_markdown_path(
        normalized_path
    )


def path_matches_any(
    path_value: str,
    patterns: list[str],
    skill_exempt: frozenset[str] = frozenset(),
) -> str | None:
    """Return the first protected pattern that still applies to ``path_value``.

    Only the broad Claude patterns can be released, and only for paths the skill
    assessment already proved ordinary (``skill_exempt``).
    """
    for pattern in patterns:
        if not path_matches_glob(path_value, pattern):
            continue
        normalized = pattern.strip().lower().replace("\\", "/")
        if _is_documented_claude_exception(path_value, normalized):
            continue
        if path_value in skill_exempt and normalized in _SKILL_EXEMPTABLE_PATTERNS:
            continue
        return pattern
    return None
