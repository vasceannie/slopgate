"""Normalize tool calls into classified file operations for assessment."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from slopgate._types import object_dict
from slopgate.adapters.opencode_projection.models import (
    OPERATION_DELETE,
    ProjectedFile,
)
from slopgate.constants import WRITE_OPERATION
from slopgate.util.payloads import extract_path_from_mapping

from .models import PROJECT_SCOPE
from .paths import SkillPath, classify_path
from .shell import EffectKind, parse_shell_effects

if TYPE_CHECKING:
    from slopgate.context import HookContext


@dataclass(frozen=True, slots=True)
class Operation:
    """One file effect; ``uncertain`` means its full effect was not proven."""

    path: str
    kind: EffectKind
    content: str | None = None
    uncertain: bool = False
    recursive: bool = False
    postimage: bool = False


@dataclass(frozen=True, slots=True)
class ClassifiedOperation:
    operation: Operation
    path: SkillPath


def context_paths(ctx: HookContext) -> list[str]:
    values = [value for value in ctx.candidate_paths if value]
    tool_path = extract_path_from_mapping(object_dict(ctx.tool_input))
    if tool_path and tool_path not in values:
        values.append(tool_path)
    return values


def native_operations(files: tuple[ProjectedFile, ...]) -> list[Operation]:
    return [
        Operation(
            file.path,
            OPERATION_DELETE if file.operation == OPERATION_DELETE else WRITE_OPERATION,
            None if file.operation == OPERATION_DELETE else file.content,
            postimage=True,
        )
        for file in files
    ]


def unknown_operations(paths: list[str]) -> list[Operation]:
    return [Operation(path, WRITE_OPERATION, uncertain=True) for path in paths]


def shell_operations(ctx: HookContext, command: str) -> list[Operation]:
    effects, unresolved = parse_shell_effects(command, ctx.cwd)
    operations = [
        Operation(
            effect.path,
            effect.kind,
            uncertain=unresolved or effect.kind in {WRITE_OPERATION, "link"},
            recursive=effect.recursive,
        )
        for effect in effects
    ]
    if not unresolved:
        return operations
    # An unaccounted segment may write any path, so no parsed effect is proof.
    known_paths = {operation.path for operation in operations}
    operations.extend(
        unknown_operations(
            [path for path in context_paths(ctx) if path not in known_paths]
        )
    )
    return operations


def classify_operations(
    ctx: HookContext, operations: list[Operation]
) -> list[ClassifiedOperation]:
    return [
        ClassifiedOperation(
            operation,
            classify_path(
                ctx,
                operation.path,
                deletion=operation.kind == OPERATION_DELETE,
                recursive=operation.recursive,
            ),
        )
        for operation in operations
    ]


def overlay_path(item: ClassifiedOperation) -> Path:
    if item.operation.kind == OPERATION_DELETE:
        return item.path.lexical
    return item.path.resolved or item.path.lexical


def overlay_for(
    operations: list[ClassifiedOperation],
) -> dict[Path, str | None]:
    return {
        overlay_path(item): item.operation.content
        for item in operations
        if item.operation.postimage and item.path.kind == PROJECT_SCOPE
    }
