"""Tests for the safe skill-authoring configuration migration."""

from __future__ import annotations

import argparse
import json

from slopgate.cli.commands import cmd_config_allow_skill_directories
from tests.skill_authoring.harness import ConfigHarness


_ORIGINAL: dict[str, object] = {
    "protected_paths": [".claude/", ".claude/skills/", ".claude/hooks/", "Makefile"],
    "custom": {"enabled": True},
}


def test_allow_skill_directories_keeps_protections(config_file: ConfigHarness) -> None:
    assert config_file.run(_ORIGINAL) == 0, "Configuration migration should succeed"
    assert config_file.document() == {
        **_ORIGINAL,
        "skill_authoring": {"enabled": True},
    }, "Protections stay; only the opt-in is added"


def test_allow_skill_directories_backs_up_original(config_file: ConfigHarness) -> None:
    config_file.run(_ORIGINAL)
    backups = config_file.backups()
    assert len(backups) == 1, "The original config should be backed up"
    assert json.loads(backups[0].read_text(encoding="utf-8")) == _ORIGINAL, (
        "The backup should contain the complete original config"
    )


def test_allow_skill_directories_rerun_writes_no_backup(
    config_file: ConfigHarness,
) -> None:
    config_file.run(_ORIGINAL)
    assert cmd_config_allow_skill_directories(argparse.Namespace()) == 0, (
        "A rerun succeeds"
    )
    assert len(config_file.backups()) == 1, "An idempotent rerun writes no new backup"
