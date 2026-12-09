from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path

from slopgate._types import is_object_dict, object_list


_SKILL_AUTHORING_KEY = "skill_authoring"
_CLAUDE_SKILL_PROTECTED_PATHS = (".claude/", ".claude/skills/")


def _bool_arg(args: argparse.Namespace, name: str, default: bool = False) -> bool:
    value = getattr(args, name, default)
    return value if isinstance(value, bool) else default


def _copy_prompt_context(base_dir: Path, resource_path: Callable[[str], Path]) -> None:
    ctx_dir = base_dir / "prompt_context"
    if ctx_dir.exists():
        return
    ctx_dir.mkdir(parents=True, exist_ok=True)
    for name in ("organization.md", "repo.md"):
        src = resource_path("prompt_context") / name
        if src.exists():
            _ = (ctx_dir / name).write_text(
                src.read_text(encoding="utf-8"), encoding="utf-8"
            )
    print(f"Created: {ctx_dir}")


def cmd_config_show(_args: argparse.Namespace) -> int:
    from slopgate.config import load_config, resolve_config_path

    config_path = resolve_config_path()
    config = load_config()
    print(f"# Config source: {config_path}")
    print(f"# Trace dir: {config.trace_dir}")
    print(f"# Root: {config.root}")
    rules_msg = (
        f"{len(config.enabled_rules)} toggles, {len(config.regex_rules)} regex rules"
    )
    print(f"# Rules: {rules_msg}")
    print(f"# Python AST: {'enabled' if config.python_ast_enabled else 'disabled'}")
    print()
    print(
        json.dumps(
            {
                "config_path": str(config_path),
                "root": str(config.root),
                "trace_dir": str(config.trace_dir),
                "enabled_rules_count": len(config.enabled_rules),
                "regex_rules_count": len(config.regex_rules),
                "python_ast_enabled": config.python_ast_enabled,
                "protected_paths": config.protected_paths,
                "skill_authoring": {"enabled": config.skill_authoring_enabled},
                "skip_paths": config.skip_paths,
            },
            indent=2,
        )
    )
    return 0


def cmd_config_init(args: argparse.Namespace) -> int:
    from slopgate.config import config_dir
    from slopgate.installer._shared import backup_existing_file_and_report
    from slopgate.resources import resource_path

    target = config_dir() / "config.json"
    if target.exists() and not _bool_arg(args, "force"):
        print(f"Config already exists: {target}")
        print("Use --force to overwrite.")
        return 1

    defaults_path = resource_path("defaults.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    backup_existing_file_and_report(target, "config")
    _ = target.write_text(defaults_path.read_text(encoding="utf-8"), encoding="utf-8")
    print(f"Created: {target}")

    log_dir = config_dir() / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    (log_dir / "async").mkdir(exist_ok=True)
    print(f"Created: {log_dir}")
    _copy_prompt_context(config_dir(), resource_path)
    return 0


def _read_config_document(config_path: Path) -> dict[str, object] | None:
    try:
        raw_config = json.loads(config_path.read_text(encoding="utf-8"))
    except OSError as exc:
        print(f"Could not read config {config_path}: {exc}", file=sys.stderr)
        return None
    except json.JSONDecodeError as exc:
        print(f"Config is not valid JSON: {exc}", file=sys.stderr)
        return None
    if not is_object_dict(raw_config):
        print(f"Config must be a JSON object: {config_path}", file=sys.stderr)
        return None
    return raw_config


def _bundled_protected_paths() -> object:
    """The protected paths ``slopgate config init`` would have written.

    Returned raw so the caller validates it exactly like a user's list.
    """
    from slopgate.resources import resource_path

    defaults: object = json.loads(
        resource_path("defaults.json").read_text(encoding="utf-8")
    )
    return defaults.get("protected_paths") if is_object_dict(defaults) else None


def _ensure_skill_authoring(config: dict[str, object]) -> bool | None:
    """Keep Claude protections intact and enable safe skill authoring.

    A document without ``protected_paths`` starts from the bundled list, so
    the opt-in never leaves a config protecting only the Claude entries.
    Returns True when ``config`` changed, False when already enabled, and None
    after reporting an invalid document.
    """
    seeded = "protected_paths" not in config
    protected_value = (
        _bundled_protected_paths() if seeded else config["protected_paths"]
    )
    protected_paths: list[str] = []
    for value in object_list(protected_value):
        if not isinstance(value, str):
            print("protected_paths must contain only strings", file=sys.stderr)
            return None
        protected_paths.append(value)
    if not isinstance(protected_value, list):
        print("protected_paths must be a list of strings", file=sys.stderr)
        return None
    section_value = config.get(_SKILL_AUTHORING_KEY)
    if _SKILL_AUTHORING_KEY in config and not is_object_dict(section_value):
        print(f"{_SKILL_AUTHORING_KEY} must be an object", file=sys.stderr)
        return None
    section: dict[str, object] = (
        dict(section_value) if is_object_dict(section_value) else {}
    )
    missing = [
        path for path in _CLAUDE_SKILL_PROTECTED_PATHS if path not in protected_paths
    ]
    already_enabled = section.get("enabled") is True
    if not seeded and not missing and already_enabled:
        return False
    config["protected_paths"] = [*protected_paths, *missing]
    section["enabled"] = True
    config[_SKILL_AUTHORING_KEY] = section
    return True


def _write_config_document(config_path: Path, config: dict[str, object]) -> int:
    from slopgate.installer._shared import backup_existing_file_and_report

    backup_existing_file_and_report(config_path, "config")
    try:
        _ = config_path.write_text(
            json.dumps(config, indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        print(f"Could not write config {config_path}: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_config_allow_skill_directories(_args: argparse.Namespace) -> int:
    """Enable safe project skill authoring without removing protected paths."""
    from slopgate.config import resolve_config_path
    from slopgate.resources import resource_path

    config_path = resolve_config_path()
    if not config_path.exists():
        print(f"Config file not found: {config_path}", file=sys.stderr)
        return 1
    if config_path.resolve() == resource_path("defaults.json").resolve():
        print(
            "The active config is the bundled default; run `slopgate config init` "
            "to create your own config first.",
            file=sys.stderr,
        )
        return 1
    config = _read_config_document(config_path)
    if config is None:
        return 1
    changed = _ensure_skill_authoring(config)
    if changed is None:
        return 1
    if not changed:
        print(f"Safe project skill authoring already enabled in {config_path}")
        return 0
    if _write_config_document(config_path, config) != 0:
        return 1
    print(f"Enabled safe project skill authoring in {config_path}")
    return 0


def cmd_config_path(_args: argparse.Namespace) -> int:
    from slopgate.config import resolve_config_path

    print(resolve_config_path())
    return 0
