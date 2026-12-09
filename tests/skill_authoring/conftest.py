"""Fixtures for safe skill-authoring tests."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from slopgate._types import ObjectDict
from slopgate.constants import (
    HOOK_EVENT_NAME_KEY,
    METADATA_CWD,
    METADATA_TOOL_NAME,
    PRE_TOOL_USE,
    SESSION_ID,
)
from slopgate.context import HookContext, build_context
from slopgate import resources
from slopgate.resources import resource_path
from tests.skill_authoring.project import SkillProject, project_for

_TOOL_INPUT_KEY = "tool_input"


@pytest.fixture
def bundled_defaults_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Make a temporary copy of ``defaults.json`` the only discoverable config.

    The copy stands in for package data, so a regression in the bundled-config
    guard can only touch ``tmp_path``, never the tracked resource.
    """
    for name in ("SLOPGATE_CONFIG", "CLAUDE_HOOK_LAYER_ROOT", "HOOK_LAYER_ROOT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SLOPGATE_CONFIG_DIR", str(tmp_path / "missing"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    bundled = tmp_path / "bundled"
    bundled.mkdir()
    copy = Path(shutil.copy2(resource_path("defaults.json"), bundled))
    original = resources.resource_path

    def isolated(name: str) -> Path:
        return copy if name == "defaults.json" else original(name)

    monkeypatch.setattr(resources, "resource_path", isolated)
    return copy


@pytest.fixture
def skill_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SkillProject:
    """An enrolled project whose global config enables safe skill authoring."""
    return project_for(tmp_path, monkeypatch)


@pytest.fixture
def skill_context(
    skill_project: SkillProject,
) -> Callable[[str, ObjectDict], HookContext]:
    def build(tool_name: str, tool_input: ObjectDict) -> HookContext:
        payload: ObjectDict = {
            SESSION_ID: "skill-authoring",
            METADATA_CWD: str(skill_project.root),
            HOOK_EVENT_NAME_KEY: PRE_TOOL_USE,
            METADATA_TOOL_NAME: tool_name,
            _TOOL_INPUT_KEY: tool_input,
        }
        return build_context(payload)

    return build
