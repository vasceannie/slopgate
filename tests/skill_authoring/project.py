"""An enrolled throwaway project with safe skill authoring switched on or off."""

from __future__ import annotations

import json
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from slopgate._types import ObjectDict
from slopgate.constants import (
    HOOK_EVENT_NAME_KEY,
    METADATA_CWD,
    METADATA_TOOL_NAME,
    PRE_TOOL_USE,
    SESSION_ID,
)
from slopgate.engine import evaluate_payload
from slopgate.models import EngineResult, RuleFinding
from slopgate.resources import resource_path

PROTECTED_RULE = "BUILTIN-PROTECTED-PATHS"
OPERATOR_GUARD_RULE = "BUILTIN-OPERATOR-CONFIG-GUARD"
_SKILL_POLICY_RULES = frozenset({PROTECTED_RULE, OPERATOR_GUARD_RULE})


def skill_text(*frontmatter: str, body: str = "Instructions.\n") -> str:
    """Render a SKILL.md whose frontmatter has ``name`` plus ``frontmatter`` lines."""
    lines = ["---", "name: demo", "description: Demo skill.", *frontmatter, "---"]
    return "\n".join(lines) + "\n" + body


@dataclass(slots=True)
class SkillProject:
    """Enrolled project, user home, and global config for one test."""

    root: Path
    home: Path
    config_path: Path

    def configure(
        self, *, enabled: bool, protected_paths: list[str] | None = None
    ) -> None:
        """Rewrite the global config from bundled defaults."""
        document: ObjectDict = json.loads(
            resource_path("defaults.json").read_text(encoding="utf-8")
        )
        document["skill_authoring"] = {"enabled": enabled}
        if protected_paths is not None:
            document["protected_paths"] = protected_paths
        self.config_path.write_text(json.dumps(document), encoding="utf-8")

    def extend_config(self, **keys: object) -> None:
        """Add raw top-level keys to the global config, e.g. ``enabled_rules``."""
        document: ObjectDict = json.loads(self.config_path.read_text(encoding="utf-8"))
        document.update(keys)
        self.config_path.write_text(json.dumps(document), encoding="utf-8")

    def put(self, relative: str, content: str) -> Path:
        """Create an existing file under the project, creating parents."""
        target = self.root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def pin_skill(self, name: str, *, alias: str) -> None:
        """Protect skill ``name`` specifically and expose it via a symlinked alias."""
        self.configure(
            enabled=True,
            protected_paths=[".claude/", ".claude/skills/", f".claude/skills/{name}/"],
        )
        pinned = self.put(f".claude/skills/{name}/SKILL.md", skill_text())
        (pinned.parent.parent / alias).symlink_to(pinned.parent)

    def payload(
        self, tool_name: str, tool_input: ObjectDict, event: str = PRE_TOOL_USE
    ) -> ObjectDict:
        return {
            SESSION_ID: "skill-authoring",
            METADATA_CWD: str(self.root),
            HOOK_EVENT_NAME_KEY: event,
            METADATA_TOOL_NAME: tool_name,
            "tool_input": tool_input,
        }

    def call(
        self,
        tool_name: str,
        tool_input: ObjectDict,
        *,
        event: str = "PreToolUse",
        platform: str = "claude",
    ) -> EngineResult:
        """Evaluate one native tool call as the given platform would send it."""
        return evaluate_payload(
            self.payload(tool_name, tool_input, event), platform=platform
        )

    def write(self, relative: str, content: str) -> EngineResult:
        """Evaluate a Claude ``Write`` of ``content`` to ``relative``."""
        return self.call("Write", {"file_path": relative, "content": content})

    def bash(self, command: str) -> EngineResult:
        """Evaluate a Claude ``Bash`` command from the project root."""
        return self.call("Bash", {"command": command})


def protected_findings(result: EngineResult) -> list[RuleFinding]:
    """Findings from the protected-path rule and the operator-only guard."""
    return [
        finding for finding in result.findings if finding.rule_id in _SKILL_POLICY_RULES
    ]


def outcomes(result: EngineResult) -> set[tuple[str | None, object]]:
    """``(decision, skill_reason)`` pairs of the skill-policy findings."""
    return {
        (finding.decision, finding.metadata.get("skill_reason"))
        for finding in protected_findings(result)
    }


def project_for(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SkillProject:
    """Build and activate an enrolled project with safe authoring enabled."""
    root = tmp_path / "project"
    root.mkdir()
    (root / "slopgate.toml").write_text(
        "[slopgate]\nenabled = true\n", encoding="utf-8"
    )
    home = tmp_path / "home"
    home.mkdir()
    project = SkillProject(root, home, tmp_path / "global-config.json")
    project.configure(enabled=True)
    monkeypatch.setenv("SLOPGATE_CONFIG", str(project.config_path))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    return project


@contextmanager
def temporary_skill_project() -> Generator[SkillProject, None, None]:
    with TemporaryDirectory() as directory:
        with pytest.MonkeyPatch.context() as monkeypatch:
            yield project_for(Path(directory), monkeypatch)
