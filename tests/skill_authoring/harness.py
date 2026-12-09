"""Shared harness for safe skill-authoring configuration tests."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pytest

from slopgate._types import object_dict
from slopgate.cli.commands import cmd_config_allow_skill_directories
from slopgate.config import load_config


@dataclass(slots=True)
class ConfigHarness:
    """A throwaway global config selected through ``SLOPGATE_CONFIG``."""

    path: Path
    monkeypatch: pytest.MonkeyPatch

    def run(self, original: Mapping[str, object] | str) -> int:
        """Write ``original`` as the active config and run the opt-in command."""
        text = original if isinstance(original, str) else json.dumps(original)
        self.path.write_text(text, encoding="utf-8")
        self.monkeypatch.setenv("SLOPGATE_CONFIG", str(self.path))
        return cmd_config_allow_skill_directories(argparse.Namespace())

    def document(self) -> dict[str, object]:
        """Return the active config as a JSON object."""
        loaded: object = json.loads(self.path.read_text(encoding="utf-8"))
        document = object_dict(loaded)
        assert document or loaded == {}, "config must stay a JSON object"
        return document

    def runtime_skill_authoring(self, section: object) -> bool:
        """Load the runtime flag from a config whose ``skill_authoring`` is ``section``."""
        self.path.write_text(json.dumps({"skill_authoring": section}), encoding="utf-8")
        self.monkeypatch.setenv("SLOPGATE_CONFIG", str(self.path))
        return load_config(repo_root=self.path.parent).skill_authoring_enabled

    def backups(self) -> list[Path]:
        """Return the backups the command wrote beside the config, oldest first."""
        return sorted(self.path.parent.glob(f"{self.path.name}.slopgate-bak-*"))
