"""Reconstruct complete file post-images for native mutation tools."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Final

from slopgate._types import ObjectDict, object_dict, object_list, string_value
from slopgate.adapters.opencode_projection.models import (
    OPENCODE_TOOL_CONTRACT_VERSION,
    OPERATION_ADD,
    OPERATION_DELETE,
    OPERATION_UPDATE,
    PROJECTION_KEY,
    ProjectedFile,
    Snapshot,
)
from slopgate.adapters.opencode_projection.snapshot import read_snapshot
from slopgate.config import resolve_repo_root
from slopgate.constants import (
    METADATA_CONTENT,
    METADATA_PATH,
    PATCH_BLOB_KEYS,
    WRITE_OPERATION,
)
from slopgate.util.payloads import extract_path_from_mapping, first_present

if TYPE_CHECKING:
    from slopgate.context import HookContext

_EDIT_OLD_KEYS: Final = ("old_string", "oldString", "oldText", "old_text")
_EDIT_NEW_KEYS: Final = ("new_string", "newString", "newText", "new_text")
_WRITE_KEYS: Final = (METADATA_CONTENT, "text", "file_text", "fileText")


def _root_and_cwd(ctx: HookContext) -> tuple[Path, Path]:
    cwd = ctx.cwd
    root = resolve_repo_root(cwd) or cwd.resolve()
    return root.resolve(strict=False), cwd


def _projection_files(ctx: HookContext) -> tuple[ProjectedFile, ...] | None:
    tool_input = ctx.tool_input
    projection = object_dict(tool_input.get(PROJECTION_KEY))
    if projection.get("status") != "projected":
        return None
    if projection.get("contract_version") != OPENCODE_TOOL_CONTRACT_VERSION:
        return None
    root, _cwd = _root_and_cwd(ctx)
    files: list[ProjectedFile] = []
    for raw in object_list(projection.get("files")):
        item = object_dict(raw)
        path = string_value(item.get(METADATA_PATH))
        content = string_value(item.get(METADATA_CONTENT))
        operation = string_value(item.get("operation"))
        preimage = item.get("preimage_sha256")
        if (
            path is None
            or content is None
            or operation not in {OPERATION_ADD, OPERATION_UPDATE, OPERATION_DELETE}
        ):
            return None
        if preimage is not None and not isinstance(preimage, str):
            return None
        file = ProjectedFile(path, content, operation, preimage)
        if not _preimage_matches(root, file):
            return None
        files.append(ProjectedFile(str(root / path), content, operation, preimage))
    return tuple(files) if files else None


def _preimage_matches(root: Path, file: ProjectedFile) -> bool:
    snapshot = read_snapshot(root, file.path)
    if file.preimage_sha256 is None:
        return snapshot == "missing"
    return isinstance(snapshot, Snapshot) and snapshot.sha256 == file.preimage_sha256


def _read_current(path_value: str, cwd: Path) -> str | None:
    path = Path(path_value).expanduser()
    if not path.is_absolute():
        path = cwd / path
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _apply_edit(content: str, edit: ObjectDict) -> str | None:
    old = first_present(edit, _EDIT_OLD_KEYS, strip=False)
    new = first_present(edit, _EDIT_NEW_KEYS, strip=False)
    if not old:
        return None
    count = content.count(old)
    if edit.get("replace_all") is True:
        return content.replace(old, new) if count else None
    if count != 1:
        return None
    return content.replace(old, new, 1)


def _edit_groups(
    ctx: HookContext, values: list[object]
) -> tuple[ProjectedFile, ...] | None:
    tool_input = ctx.tool_input
    fallback = extract_path_from_mapping(tool_input)
    cwd = ctx.cwd
    contents: dict[str, str] = {}
    order: list[str] = []
    for raw in values:
        edit = object_dict(raw)
        path = extract_path_from_mapping(edit) or fallback
        if not path:
            return None
        if path not in contents:
            current = _read_current(path, cwd)
            if current is None:
                return None
            contents[path] = current
            order.append(path)
        updated = _apply_edit(contents[path], edit)
        if updated is None:
            return None
        contents[path] = updated
    return tuple(
        ProjectedFile(path, contents[path], OPERATION_UPDATE, None) for path in order
    )


def _patch_files(ctx: HookContext) -> tuple[ProjectedFile, ...] | None:
    tool_input = ctx.tool_input
    patch_text = first_present(tool_input, PATCH_BLOB_KEYS, strip=False)
    if not patch_text:
        return None
    root, cwd = _root_and_cwd(ctx)
    from .patches import project_apply_patch

    projected = project_apply_patch(patch_text, root, cwd)
    if projected is None:
        return None
    files = tuple(
        ProjectedFile(
            str(root / item.path) if not Path(item.path).is_absolute() else item.path,
            item.content,
            item.operation,
            item.preimage_sha256,
        )
        for item in projected
    )
    return files if all(_preimage_matches(root, item) for item in projected) else None


def _write_file(ctx: HookContext) -> tuple[ProjectedFile, ...] | None:
    tool_input = ctx.tool_input
    path = extract_path_from_mapping(tool_input)
    content = first_present(tool_input, _WRITE_KEYS, strip=False)
    if not path or not any(key in tool_input for key in _WRITE_KEYS):
        return None
    return (ProjectedFile(path, content, WRITE_OPERATION, None),)


def reconstruct_mutations(ctx: HookContext) -> tuple[ProjectedFile, ...] | None:
    """Return complete ordered file post-images, or None when unresolved."""
    projected = _projection_files(ctx)
    if projected is not None:
        return projected
    tool_input = ctx.tool_input
    tool_name = ctx.tool_name.casefold().replace("_", "")
    if tool_name in {"applypatch", "patch"} or any(
        key in tool_input for key in PATCH_BLOB_KEYS
    ):
        return _patch_files(ctx)
    if (
        tool_name == WRITE_OPERATION
        or METADATA_CONTENT in tool_input
        and tool_name not in {"edit", "multiedit"}
    ):
        return _write_file(ctx)
    if tool_name in {"edit", "multiedit", "notebookedit"}:
        values = object_list(tool_input.get("edits"))
        if values:
            return _edit_groups(ctx, values)
        path = extract_path_from_mapping(tool_input)
        return _edit_groups(ctx, [tool_input]) if path else None
    return None
