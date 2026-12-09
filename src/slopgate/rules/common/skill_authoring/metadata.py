"""Complete-package inspection for skill metadata and entrypoints."""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Final, cast

import yaml

from .models import (
    CAPABILITY_METADATA,
    INJECTED_SHELL,
    PLUGIN_ENTRYPOINT,
    UNRESOLVED_MUTATION,
)

FRONTMATTER_KEYS: Final = frozenset(
    {
        "name",
        "description",
        "license",
        "compatibility",
        "metadata",
        "argument-hint",
        "disable-model-invocation",
        "user-invocable",
    }
)
INJECTED_COMMAND: Final = re.compile(r"!`|^\s*```!", re.MULTILINE)
CODEX_SKILL_METADATA: Final = Path("agents/openai.yaml")
PACKAGE_ENTRYPOINTS: Final = (
    Path(".claude-plugin"),
    Path(".mcp.json"),
    Path("hooks/hooks.json"),
)
_INVALID_YAML: Final = object()


def _yaml_object(text: str) -> object:
    try:
        return cast(object, yaml.safe_load(text))
    except (yaml.YAMLError, RecursionError):
        return _INVALID_YAML


def _yaml_mapping(value: object) -> Mapping[object, object] | None:
    if not isinstance(value, Mapping):
        return None
    return cast(Mapping[object, object], value)


def frontmatter_reason(text: str) -> str | None:
    lines = text.removeprefix("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    # Only a column-zero delimiter closes frontmatter; an indented ``---`` is
    # block-scalar content, and keys after it still reach the host.
    end = next(
        (
            index
            for index in range(1, len(lines))
            if lines[index].rstrip() in {"---", "..."}
        ),
        None,
    )
    if end is None:
        return UNRESOLVED_MUTATION
    loaded = _yaml_object("\n".join(lines[1:end]))
    if loaded is _INVALID_YAML:
        return UNRESOLVED_MUTATION
    if loaded is None:
        return UNRESOLVED_MUTATION
    mapping = _yaml_mapping(loaded)
    if mapping is None:
        return UNRESOLVED_MUTATION
    string_keys = {key for key in mapping if isinstance(key, str)}

    return (
        None
        if len(string_keys) == len(mapping) and string_keys.issubset(FRONTMATTER_KEYS)
        else CAPABILITY_METADATA
    )


def injected_shell(text: str) -> bool:
    return INJECTED_COMMAND.search(text) is not None


def codex_metadata_reason(text: str) -> str | None:
    loaded = _yaml_object(text)
    mapping = _yaml_mapping(loaded)
    if loaded is _INVALID_YAML or mapping is None:
        return CAPABILITY_METADATA
    if not set(mapping).issubset({"interface", "policy"}):
        return CAPABILITY_METADATA
    interface = mapping.get("interface")
    if interface is not None and not isinstance(interface, Mapping):
        return CAPABILITY_METADATA
    policy = mapping.get("policy")
    if policy is None:
        return None
    if not isinstance(policy, Mapping):
        return CAPABILITY_METADATA
    policy_mapping = cast(Mapping[object, object], policy)
    if set(policy_mapping) - {"allow_implicit_invocation"}:
        return CAPABILITY_METADATA
    implicit = policy_mapping.get("allow_implicit_invocation")
    return (
        None if implicit is None or isinstance(implicit, bool) else CAPABILITY_METADATA
    )


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _overlay_text(path: Path, overlay: Mapping[Path, str | None]) -> str | None:
    return overlay[path] if path in overlay else _read_text(path)


def _entrypoint_exists(path: Path, overlay: Mapping[Path, str | None]) -> bool:
    if path in overlay:
        return overlay[path] is not None
    if path.name == ".claude-plugin":
        if any(
            item.is_relative_to(path) and content is not None
            for item, content in overlay.items()
        ):
            return True
        return path.is_dir()
    return path.is_file()


def package_root_for(
    path: Path, skill_root: Path, overlay: Mapping[Path, str | None]
) -> Path:
    if path.name == "SKILL.md":
        return path.parent
    if path.is_dir() and (
        (path / "SKILL.md").is_file() or overlay.get(path / "SKILL.md") is not None
    ):
        return path
    current = path.parent
    while current != skill_root and current.is_relative_to(skill_root):
        entry = current / "SKILL.md"
        if entry in overlay and overlay[entry] is not None:
            return current
        if entry.is_file():
            return current
        current = current.parent
    relative = path.relative_to(skill_root)
    return skill_root / relative.parts[0] if relative.parts else skill_root


def _skill_reason(package: Path, overlay: Mapping[Path, str | None]) -> str | None:
    skill_file = package / "SKILL.md"
    skill_text = _overlay_text(skill_file, overlay)
    if skill_text is None and skill_file not in overlay and skill_file.exists():
        return UNRESOLVED_MUTATION
    if skill_text is None:
        return None
    if injected_shell(skill_text):
        return INJECTED_SHELL
    return frontmatter_reason(skill_text)


def _entrypoint_reason(package: Path, overlay: Mapping[Path, str | None]) -> str | None:
    return (
        PLUGIN_ENTRYPOINT
        if any(
            _entrypoint_exists(package / relative, overlay)
            for relative in PACKAGE_ENTRYPOINTS
        )
        else None
    )


def _codex_reason(package: Path, overlay: Mapping[Path, str | None]) -> str | None:
    codex_file = package / CODEX_SKILL_METADATA
    codex_text = _overlay_text(codex_file, overlay)
    if codex_text is None and codex_file not in overlay and codex_file.exists():
        return UNRESOLVED_MUTATION
    return codex_metadata_reason(codex_text) if codex_text is not None else None


def package_reason(package: Path, overlay: Mapping[Path, str | None]) -> str | None:
    """Return the first elevated or unresolved feature in the full package."""
    for inspect in (_skill_reason, _entrypoint_reason, _codex_reason):
        reason = inspect(package, overlay)
        if reason is not None:
            return reason
    return None
