"""Shared lexical, containment, and pattern helpers for skill paths."""

from __future__ import annotations

import os
from pathlib import Path

from slopgate.constants import PLATFORM_OPENCODE
from slopgate.util.payloads import path_matches_glob
from slopgate.util.platform import is_link_or_junction, user_config_dir

from .types import BROAD_SKILL_PATTERNS, SKILL_PAIRS, PathRequest, SkillPath


def lexical_path(path_value: str, cwd: Path) -> Path:
    candidate = Path(path_value.replace("\\", "/")).expanduser()
    return candidate if candidate.is_absolute() else cwd / candidate


def resolved_path(path: Path) -> Path | None:
    try:
        return path.resolve(strict=False)
    except OSError:
        return None


def deletion_entry(lexical: Path) -> Path:
    """The directory entry a deletion removes, with ``..`` walked physically.

    The kernel resolves every ``..`` after following the links before it, so
    ``skills/demo/..`` removes the skills root itself, not an entry in ``demo``.
    """
    if ".." not in lexical.parts:
        return lexical
    if lexical.name == "..":
        return resolved_path(lexical) or lexical
    parent = resolved_path(lexical.parent)
    return lexical if parent is None else parent / lexical.name


def global_roots() -> tuple[Path, ...]:
    home = Path.home()
    roots = (
        home / ".claude" / "skills",
        home / ".agents" / "skills",
        user_config_dir(PLATFORM_OPENCODE) / "skills",
        home / ".codex" / "skills",
    )
    return tuple(root.resolve(strict=False) for root in roots)


def root_with_pair(path: Path) -> Path | None:
    prefix = Path(path.anchor) if path.is_absolute() else Path()
    parts = path.parts[1:] if path.is_absolute() else path.parts
    for index, part in enumerate(parts[:-1]):
        prefix /= part
        if (part.casefold(), parts[index + 1].casefold()) in SKILL_PAIRS:
            return prefix / parts[index + 1]
    return None


def skill_root(path: Path, enrolled: Path) -> Path | None:
    root = root_with_pair(path)
    return root if root is not None and root.is_relative_to(enrolled) else None


def looks_like_skill(path: Path) -> bool:
    parts = tuple(part.casefold() for part in path.parts)
    return any(
        parts[index : index + 2] in SKILL_PAIRS
        for index in range(max(0, len(parts) - 1))
    )


def unmanaged_path(request: PathRequest) -> SkillPath:
    """Classify a path that no enrolled project skill root contains."""
    kind = "global" if looks_like_skill(request.lexical) else "none"
    scope = "global" if kind == "global" else None
    return SkillPath(
        kind, request.path_value, request.lexical, request.resolved, None, scope
    )


def pattern_allows_skill(path_value: str, patterns: list[str]) -> bool:
    matched = [
        pattern for pattern in patterns if path_matches_glob(path_value, pattern)
    ]
    return all(
        pattern.strip().casefold().replace("\\", "/") in BROAD_SKILL_PATTERNS
        for pattern in matched
    )


def spellings_allow_skill(spellings: set[str], patterns: list[str], cwd: Path) -> bool:
    """Whether only broad Claude patterns protect every spelling to be exempted.

    A symlinked alias must not borrow the broad exemption for a resolved target
    that a specific pattern pins, so resolved and cwd-relative spellings count.
    """
    relative = {
        str(path.relative_to(cwd))
        for path in map(Path, spellings)
        if path.is_absolute() and path.is_relative_to(cwd)
    }
    return all(pattern_allows_skill(value, patterns) for value in spellings | relative)


def multiply_linked(path: Path) -> bool:
    try:
        return path.is_file() and os.stat(path).st_nlink > 1
    except OSError:
        return False


def exemption_spellings(path: SkillPath) -> set[str]:
    values = {path.path, str(path.lexical)}
    if path.resolved is not None:
        values.add(str(path.resolved))
    return values


def deletion_spellings(path: SkillPath) -> set[str]:
    """Spellings of every entry a deletion removes.

    That is the lexical and parent-resolved entry, plus the link target when a
    trailing ``/`` makes a recursive deletion follow a symlink into it.
    """
    values = {path.path, str(path.lexical)}
    parent = resolved_path(path.lexical.parent)
    if parent is not None:
        values.add(str(parent / path.lexical.name))
    follows = path.path.rstrip().endswith(("/", "/."))
    if follows and path.resolved is not None and is_link_or_junction(path.lexical):
        values.add(str(path.resolved))
    return values


def is_exempt_candidate(path_value: str, cwd: Path, exempt: frozenset[str]) -> bool:
    if path_value in exempt:
        return True
    lexical = lexical_path(path_value, cwd)
    resolved = resolved_path(lexical)
    return str(lexical) in exempt or (resolved is not None and str(resolved) in exempt)
