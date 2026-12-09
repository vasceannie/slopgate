"""Behavior of the safe skill-authoring opt-in configuration."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from pathlib import Path

import pytest

from slopgate.cli.commands import cmd_config_allow_skill_directories
from slopgate.resources import resource_path
from tests.skill_authoring.harness import ConfigHarness

_CLAUDE_ENTRIES = [".claude/", ".claude/skills/"]


@pytest.mark.parametrize(
    ("original", "expected_paths"),
    [
        ({"protected_paths": [".claude/hooks/"]}, [".claude/hooks/", *_CLAUDE_ENTRIES]),
        ({"protected_paths": []}, _CLAUDE_ENTRIES),
    ],
    ids=["old-unlock-repaired", "empty-list"],
)
def test_enable_restores_claude_entries_without_resetting_policy(
    config_file: ConfigHarness,
    original: dict[str, object],
    expected_paths: list[str],
) -> None:
    assert config_file.run(original) == 0, "migration should succeed"
    updated = config_file.document()
    assert updated["protected_paths"] == expected_paths, (
        "missing Claude entries are appended, existing order is preserved"
    )
    assert updated["skill_authoring"] == {"enabled": True}, "opt-in is enabled"


@pytest.mark.parametrize(
    "section",
    [{}, {"skill_authoring": {"enabled": True}}],
    ids=["disabled", "already-enabled"],
)
def test_missing_protected_paths_starts_from_bundled_defaults(
    config_file: ConfigHarness, section: dict[str, object]
) -> None:
    bundled: list[str] = json.loads(
        resource_path("defaults.json").read_text(encoding="utf-8")
    )["protected_paths"]
    assert config_file.run({"custom": 1, **section}) == 0, "opt-in should succeed"
    updated = config_file.document()
    assert updated["protected_paths"] == bundled, (
        "an omitted list keeps every bundled protection, e.g. the Slopgate "
        "config file and Makefile"
    )
    assert updated["custom"] == 1, "unrelated keys survive"
    assert updated["skill_authoring"] == {"enabled": True}, "opt-in is enabled"


@pytest.mark.parametrize(
    "original",
    [
        "{not json",
        {"protected_paths": "oops"},
        {"protected_paths": None},
        {"protected_paths": [".claude/", 3]},
        {"protected_paths": [], "skill_authoring": "yes"},
        {"protected_paths": [], "skill_authoring": None},
        "[]",
    ],
    ids=[
        "bad-json",
        "non-list",
        "null-list",
        "non-string-item",
        "non-object-section",
        "null-section",
        "non-object",
    ],
)
def test_invalid_documents_fail_without_rewriting(
    config_file: ConfigHarness, original: Mapping[str, object] | str
) -> None:
    text = original if isinstance(original, str) else json.dumps(original)
    assert config_file.run(original) != 0, "invalid documents must not report success"
    assert config_file.path.read_text(encoding="utf-8") == text, (
        "an invalid document is left untouched"
    )
    assert config_file.backups() == [], "a refused change leaves no backup"


@pytest.mark.usefixtures("bundled_defaults_only")
def test_bundled_defaults_are_refused() -> None:
    assert cmd_config_allow_skill_directories(argparse.Namespace()) == 1, (
        "the bundled default config is refused"
    )


def test_bundled_defaults_are_left_untouched(bundled_defaults_only: Path) -> None:
    before = bundled_defaults_only.read_bytes()
    cmd_config_allow_skill_directories(argparse.Namespace())
    assert bundled_defaults_only.read_bytes() == before, "package data is untouched"


@pytest.mark.parametrize(
    ("section", "expected"),
    [
        ({"enabled": True}, True),
        ({"enabled": "true"}, False),
        ({"enabled": 1}, False),
        ({}, False),
        ("x", False),
    ],
)
def test_only_literal_true_enables_runtime_flag(
    config_file: ConfigHarness, section: object, expected: bool
) -> None:
    assert config_file.runtime_skill_authoring(section) is expected, (
        "only literal boolean true in the global config enables safe authoring"
    )
