"""Shared fixtures for slopgate tests."""

from __future__ import annotations
import json
import os
import shutil
from collections.abc import Callable, Generator
from pathlib import Path
from typing import cast
import pytest
from slopgate._types import ObjectDict, object_dict, string_value
from slopgate.lint._config import reset_config
from slopgate.engine import evaluate_payload
from slopgate.models import EngineResult
from tests.native.environment import isolate_native_data_dirs
from tests.native.hosts import FakeHosts, install_fake_hosts
from tests.skill_authoring.harness import ConfigHarness

BUNDLE_ROOT = Path(__file__).resolve().parents[1]
__all__ = [
    "_slopgate_env",
    "config_file",
    "native_data_dirs",
    "native_hosts",
    "reset_lint_config",
]


@pytest.fixture
def native_data_dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Isolate native Windows data directories for selected tests."""
    isolate_native_data_dirs(monkeypatch, tmp_path)


@pytest.fixture
def native_hosts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    native_data_dirs: None,
) -> FakeHosts:
    """Isolated native managers, requested explicitly and never autouse."""
    _ = native_data_dirs
    return install_fake_hosts(monkeypatch, tmp_path)


@pytest.fixture
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ConfigHarness:
    """A throwaway global config selected through ``SLOPGATE_CONFIG``."""
    return ConfigHarness(tmp_path / "config.json", monkeypatch)


_RESOURCES = BUNDLE_ROOT / "src" / "slopgate" / "resources"


@pytest.fixture(autouse=True)
def reset_lint_config() -> Generator[None, None, None]:
    """Reset lint QualityConfig singleton after each test."""
    yield
    reset_config()


@pytest.fixture(autouse=True)
def reset_python_ast_import_globals() -> Generator[None, None, None]:
    """Reset module-level Python AST import failure flags between tests."""
    import slopgate.rules

    slopgate.rules._PYTHON_AST_IMPORT_ERROR = None
    slopgate.rules._python_ast_import_error = None
    slopgate.rules._PYTHON_AST_IMPORT_REPORTED = False
    slopgate.rules._python_ast_import_reported = False
    yield
    slopgate.rules._PYTHON_AST_IMPORT_ERROR = None
    slopgate.rules._python_ast_import_error = None
    slopgate.rules._PYTHON_AST_IMPORT_REPORTED = False
    slopgate.rules._python_ast_import_reported = False


@pytest.fixture(autouse=True)
def _slopgate_env(tmp_path: Path) -> Generator[None, None, None]:
    """Set up slopgate env vars for every test.

    Points SLOPGATE_ROOT to a tmp dir with config + logs.
    Points SLOPGATE_CONFIG to the bundled defaults.json.
    """
    old_root = os.environ.get("SLOPGATE_ROOT")
    old_config = os.environ.get("SLOPGATE_CONFIG")
    old_legacy = os.environ.get("CLAUDE_HOOK_LAYER_ROOT")
    test_root = tmp_path / "slopgate_root"
    test_root.mkdir(exist_ok=True)
    (test_root / "logs").mkdir(exist_ok=True)
    (test_root / "logs" / "async").mkdir(exist_ok=True)
    if (_RESOURCES / "prompt_context").exists():
        _ = shutil.copytree(_RESOURCES / "prompt_context", test_root / "prompt_context")
    os.environ["SLOPGATE_ROOT"] = str(test_root)
    os.environ["SLOPGATE_CONFIG"] = str(_RESOURCES / "defaults.json")
    _ = os.environ.pop("CLAUDE_HOOK_LAYER_ROOT", None)
    _ = os.environ.pop("HOOK_LAYER_ROOT", None)
    enrollment_marker = BUNDLE_ROOT / "slopgate.toml"
    if not enrollment_marker.exists():
        enrollment_marker.write_text("[slopgate]\nenabled = true\n", encoding="utf-8")
    yield
    # Keep slopgate.toml in place: xdist workers share this repo and teardown races
    # break enrollment when one worker deletes the marker another still needs.
    if old_root is None:
        _ = os.environ.pop("SLOPGATE_ROOT", None)
    else:
        os.environ["SLOPGATE_ROOT"] = old_root
    if old_config is None:
        _ = os.environ.pop("SLOPGATE_CONFIG", None)
    else:
        os.environ["SLOPGATE_CONFIG"] = old_config
    if old_legacy is not None:
        os.environ["CLAUDE_HOOK_LAYER_ROOT"] = old_legacy


@pytest.fixture
def bundle_root() -> Path:
    return BUNDLE_ROOT


@pytest.fixture
def load_fixture() -> Callable[[str], ObjectDict]:
    """Return a callable that loads a fixture JSON by name."""

    def _load(name: str) -> ObjectDict:
        fixture_path = BUNDLE_ROOT / "fixtures" / name
        raw = fixture_path.read_text(encoding="utf-8")
        payload = object_dict(cast(object, json.loads(raw)))
        cwd = payload.get("cwd")
        if cwd is None:
            payload["cwd"] = str(BUNDLE_ROOT)
        else:
            cwd_path = Path(str(cwd))
            if not cwd_path.exists():
                payload["cwd"] = str(BUNDLE_ROOT)
        return payload

    return _load


@pytest.fixture
def evaluate() -> Callable[[ObjectDict], EngineResult]:
    """Return the evaluate_payload callable."""
    return evaluate_payload


@pytest.fixture
def tmp_project(tmp_path: Path) -> Generator[Path, None, None]:
    """Create a temp directory with slopgate config."""
    project_dir = tmp_path / "project"
    project_dir.mkdir(exist_ok=True)
    (project_dir / "logs").mkdir(exist_ok=True)
    (project_dir / "logs" / "async").mkdir(exist_ok=True)
    _ = (project_dir / "slopgate.toml").write_text(
        "[slopgate]\nenabled = true\n", encoding="utf-8"
    )
    if (_RESOURCES / "prompt_context").exists():
        _ = shutil.copytree(
            _RESOURCES / "prompt_context", project_dir / "prompt_context"
        )
    old_root = os.environ.get("SLOPGATE_ROOT")
    old_config = os.environ.get("SLOPGATE_CONFIG")
    os.environ["SLOPGATE_ROOT"] = str(project_dir)
    os.environ["SLOPGATE_CONFIG"] = str(_RESOURCES / "defaults.json")
    yield project_dir
    if old_root is None:
        _ = os.environ.pop("SLOPGATE_ROOT", None)
    else:
        os.environ["SLOPGATE_ROOT"] = old_root
    if old_config is None:
        _ = os.environ.pop("SLOPGATE_CONFIG", None)
    else:
        os.environ["SLOPGATE_CONFIG"] = old_config


@pytest.fixture
def langgraph_project(tmp_path: Path) -> Generator[Path, None, None]:
    """Create a temp project with a pyproject.toml declaring langgraph."""
    _ = (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["langgraph>=0.2"]\n',
        encoding="utf-8",
    )
    (tmp_path / "src").mkdir(exist_ok=True)
    (tmp_path / "logs").mkdir(exist_ok=True)
    (tmp_path / "logs" / "async").mkdir(exist_ok=True)
    _ = (tmp_path / "slopgate.toml").write_text(
        "[slopgate]\nenabled = true\n", encoding="utf-8"
    )
    old_root = os.environ.get("SLOPGATE_ROOT")
    os.environ["SLOPGATE_ROOT"] = str(tmp_path)
    yield tmp_path
    if old_root is None:
        _ = os.environ.pop("SLOPGATE_ROOT", None)
    else:
        os.environ["SLOPGATE_ROOT"] = old_root


@pytest.fixture
def pretool_write() -> Callable[[str, str, str | None], ObjectDict]:
    """Build a PreToolUse Write payload."""

    def _build(file_path: str, content: str, cwd: str | None = None) -> ObjectDict:
        return {
            "session_id": "t",
            "cwd": cwd or str(BUNDLE_ROOT),
            "hook_event_name": "PreToolUse",
            "tool_name": "Write",
            "tool_input": {"file_path": file_path, "content": content},
        }

    return _build


@pytest.fixture
def pretool_bash() -> Callable[[str, str | None], ObjectDict]:
    """Build a PreToolUse Bash payload."""

    def _build(command: str, cwd: str | None = None) -> ObjectDict:
        return {
            "session_id": "t",
            "cwd": cwd or str(BUNDLE_ROOT),
            "hook_event_name": "PreToolUse",
            "tool_name": "Bash",
            "tool_input": {"command": command},
        }

    return _build


def require_output(result: EngineResult) -> ObjectDict:
    assert result.output is not None, "Expected structured output, got None"
    return result.output


def hook_output(result: EngineResult) -> ObjectDict:
    assert result.output is not None, "Expected structured output, got None"
    return object_dict(result.output.get("hookSpecificOutput"))


def nested_output(mapping: ObjectDict, key: str) -> ObjectDict:
    raw: object = mapping.get(key, {})
    return object_dict(raw)


def output_string(mapping: ObjectDict, key: str, default: str = "") -> str:
    value = string_value(mapping.get(key))
    return value if value is not None else default


def required_string(mapping: ObjectDict, key: str) -> str:
    value = string_value(mapping.get(key))
    assert value is not None, (
        f"Expected string at key '{key}', got: {mapping.get(key)!r}"
    )
    return value


def assert_denied_by(
    result: EngineResult, rule_id: str, msg_fragment: str = ""
) -> None:
    """Assert output is deny and the specific rule_id appears in the reason."""
    spec = hook_output(result)
    decision = output_string(spec, "permissionDecision") or None
    if decision is None:
        inner = nested_output(spec, "decision")
        decision = output_string(inner, "behavior") or None
        reason = output_string(inner, "message")
    else:
        reason = output_string(spec, "permissionDecisionReason")
    assert decision == "deny", f"Expected deny, got {decision}. Output: {result.output}"
    assert rule_id in reason, f"Expected {rule_id} in reason, got: {reason}"
    if msg_fragment:
        assert msg_fragment.lower() in reason.lower(), (
            f"Expected '{msg_fragment}' in reason"
        )


def assert_blocked(result: EngineResult, rule_id: str = "") -> None:
    """Assert top-level decision='block' (Stop/ConfigChange)."""
    output = require_output(result)
    assert output_string(output, "decision") == "block", (
        f"Expected block, got: {result.output}"
    )
    if rule_id:
        reason = output_string(output, "reason")
        assert rule_id in reason, f"Expected {rule_id} in reason, got: {reason}"


def assert_not_denied(result: EngineResult) -> None:
    """Assert the result either has no output or does not deny."""
    if result.output is None:
        return
    spec = hook_output(result)
    decision = output_string(spec, "permissionDecision") or None
    assert decision != "deny", (
        f"Expected no deny but got: {output_string(spec, 'permissionDecisionReason')}"
    )


def finding_ids(result: EngineResult) -> set[str]:
    """Get the set of rule IDs from findings."""
    return {f.rule_id for f in result.findings}
