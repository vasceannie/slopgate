"""Root-order and project-enrollment decisions for skill paths."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from slopgate.config import resolve_repo_root

from .deletion import classify_deletion, global_deletion
from .shared import (
    deletion_entry,
    global_roots,
    lexical_path,
    looks_like_skill,
    multiply_linked,
    resolved_path,
    skill_root,
    unmanaged_path,
)
from .types import PathRequest, ProjectRequest, SkillPath
from ..models import GLOBAL_SKILL_SCOPE, PROJECT_SCOPE

if TYPE_CHECKING:
    from slopgate.context import HookContext


def _global_path(request: PathRequest) -> SkillPath | None:
    roots = global_roots()
    lexical_root = next(
        (root for root in roots if request.lexical.is_relative_to(root)), None
    )
    if request.deletion:
        return global_deletion(request, roots, lexical_root)
    resolved_root = next(
        (
            root
            for root in roots
            if request.resolved is not None and request.resolved.is_relative_to(root)
        ),
        None,
    )
    if lexical_root is not None and resolved_root is None:
        return SkillPath(
            "escape",
            request.path_value,
            request.lexical,
            request.resolved,
            lexical_root,
            None,
        )
    root = resolved_root or lexical_root
    if root is None:
        return None
    return SkillPath(
        "global",
        request.path_value,
        request.lexical,
        request.resolved,
        root,
        GLOBAL_SKILL_SCOPE,
    )


def _project_path(request: ProjectRequest) -> SkillPath:
    lexical_root = skill_root(request.lexical, request.enrolled)
    resolved_root = skill_root(request.resolved, request.enrolled)
    root = lexical_root or resolved_root
    if root is None:
        return SkillPath(
            "none", request.path_value, request.lexical, request.resolved, None, None
        )
    if resolved_root is None:
        return SkillPath(
            "escape", request.path_value, request.lexical, request.resolved, root, None
        )
    root = (
        resolved_root
        if lexical_root is not None and resolved_root != lexical_root
        else root
    )
    if not request.resolved.is_relative_to(root):
        return SkillPath(
            "escape", request.path_value, request.lexical, request.resolved, root, None
        )
    return SkillPath(
        "project",
        request.path_value,
        request.lexical,
        request.resolved,
        root,
        PROJECT_SCOPE,
        multiply_linked(request.resolved),
    )


def _enrolled_path(request: PathRequest, enrolled: Path) -> SkillPath:
    if request.deletion:
        return classify_deletion(request, enrolled)
    if request.resolved is None:
        return SkillPath(
            "unresolved", request.path_value, request.lexical, None, None, None
        )
    lexical_root = skill_root(request.lexical, enrolled)
    resolved_root = skill_root(request.resolved, enrolled)
    if lexical_root is not None or resolved_root is not None:
        project = ProjectRequest(
            request.path_value, request.lexical, request.resolved, enrolled
        )
        return _project_path(project)
    if looks_like_skill(request.lexical) or looks_like_skill(request.resolved):
        return SkillPath(
            "global",
            request.path_value,
            request.lexical,
            request.resolved,
            None,
            GLOBAL_SKILL_SCOPE,
        )
    return SkillPath(
        "none", request.path_value, request.lexical, request.resolved, None, None
    )


def _enrolled_root(ctx: HookContext) -> Path | None:
    try:
        discovered = resolve_repo_root(ctx.cwd)
        configured = ctx.config.repo_root.resolve(strict=False)
    except OSError:
        return None
    if discovered is None or discovered.resolve(strict=False) != configured:
        return None
    return discovered


def classify_path(
    ctx: HookContext,
    path_value: str,
    *,
    deletion: bool = False,
    recursive: bool = False,
) -> SkillPath:
    """Classify skill paths, prioritizing personal roots over repo containment."""
    lexical = lexical_path(path_value.rstrip("/"), ctx.cwd)
    lexical = deletion_entry(lexical) if deletion else lexical
    request = PathRequest(
        path_value, lexical, resolved_path(lexical), deletion, recursive
    )
    personal = _global_path(request)
    if personal is not None:
        return personal
    if request.resolved is None:
        return SkillPath("unresolved", path_value, lexical, None, None, None)
    enrolled = _enrolled_root(ctx)
    if enrolled is None:
        return unmanaged_path(request)
    return _enrolled_path(request, enrolled.resolve(strict=False))
