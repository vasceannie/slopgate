"""Ordered safety checks for unlink and recursive deletion effects."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from slopgate.util.platform import is_link_or_junction

from .shared import resolved_path, skill_root, unmanaged_path
from .types import DeletionState, PathRequest, SkillPath, SKILL_PAIRS
from ..models import GLOBAL_SKILL_SCOPE, PROJECT_SCOPE


def global_deletion(
    request: PathRequest, roots: tuple[Path, ...], lexical_root: Path | None
) -> SkillPath | None:
    parent = resolved_path(request.lexical.parent)
    parent_root = next(
        (root for root in roots if parent is not None and parent.is_relative_to(root)),
        None,
    )
    follows_link = request.recursive and request.path_value.rstrip().endswith(
        ("/", "/.")
    )
    if follows_link and is_link_or_junction(request.lexical):
        target_root = next(
            (
                root
                for root in roots
                if request.resolved is not None
                and request.resolved.is_relative_to(root)
            ),
            None,
        )
        if target_root is None:
            return SkillPath(
                "escape",
                request.path_value,
                request.lexical,
                request.resolved,
                lexical_root,
                None,
            )
        return SkillPath(
            "global",
            request.path_value,
            request.lexical,
            request.resolved,
            target_root,
            GLOBAL_SKILL_SCOPE,
        )
    if parent_root is not None:
        return SkillPath(
            "global",
            request.path_value,
            request.lexical,
            request.resolved,
            parent_root,
            GLOBAL_SKILL_SCOPE,
        )
    return None


def _skill_root_ancestor(path: Path, enrolled: Path) -> Path | None:
    if not path.is_relative_to(enrolled):
        return None
    current = enrolled
    for part in path.relative_to(enrolled).parts:
        current /= part
        if part.casefold() in {pair[0] for pair in SKILL_PAIRS}:
            return current / "skills"
    return None


def _linked_deletion(state: DeletionState) -> SkillPath | None:
    request = state.request
    follows = request.recursive and request.path_value.rstrip().endswith(("/", "/."))
    if not follows or not is_link_or_junction(request.lexical):
        return None
    target_root = (
        skill_root(request.resolved, state.enrolled) if request.resolved else None
    )
    if target_root is None:
        return SkillPath(
            "escape",
            request.path_value,
            request.lexical,
            request.resolved,
            state.root,
            None,
        )
    return SkillPath(
        "project",
        request.path_value,
        request.lexical,
        request.resolved,
        target_root,
        PROJECT_SCOPE,
    )


def _ancestor_deletion(state: DeletionState) -> SkillPath | None:
    request = state.request
    if state.root is None and state.ancestor is not None:
        if state.ancestor.is_relative_to(request.lexical):
            return SkillPath(
                "unresolved",
                request.path_value,
                request.lexical,
                request.resolved,
                state.ancestor,
                PROJECT_SCOPE,
            )
    return None


def _outside_deletion(state: DeletionState) -> SkillPath | None:
    return None if state.root is not None else unmanaged_path(state.request)


def _root_deletion(state: DeletionState) -> SkillPath | None:
    root = state.root
    lexical = state.request.lexical
    if root is not None and (lexical == root or root.is_relative_to(lexical)):
        return SkillPath(
            "unresolved",
            state.request.path_value,
            lexical,
            state.request.resolved,
            root,
            PROJECT_SCOPE,
        )
    return None


def _parent_unresolved(state: DeletionState) -> SkillPath | None:
    root = state.root
    if root is not None and resolved_path(state.request.lexical.parent) is None:
        return SkillPath(
            "unresolved",
            state.request.path_value,
            state.request.lexical,
            None,
            root,
            PROJECT_SCOPE,
        )
    return None


def _parent_escape(state: DeletionState) -> SkillPath | None:
    root = state.root
    parent = resolved_path(state.request.lexical.parent)
    if root is not None and parent is not None and not parent.is_relative_to(root):
        return SkillPath(
            "escape",
            state.request.path_value,
            state.request.lexical,
            state.request.resolved,
            root,
            None,
        )
    return None


_CHECKS: Final[tuple[Callable[[DeletionState], SkillPath | None], ...]] = (
    _linked_deletion,
    _ancestor_deletion,
    _outside_deletion,
    _root_deletion,
    _parent_unresolved,
    _parent_escape,
)


def classify_deletion(request: PathRequest, enrolled: Path) -> SkillPath:
    lexical = request.lexical
    root = skill_root(lexical.parent, enrolled) or skill_root(lexical, enrolled)
    ancestor = _skill_root_ancestor(lexical, enrolled)
    state = DeletionState(request, enrolled, root, ancestor)
    for check in _CHECKS:
        result = check(state)
        if result is not None:
            return result
    return SkillPath(
        "project", request.path_value, lexical, request.resolved, root, PROJECT_SCOPE
    )
