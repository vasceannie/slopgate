"""Direct behavior tests for package metadata assessment."""

from __future__ import annotations

from pathlib import Path

import pytest

from slopgate.rules.common.skill_authoring.metadata import (
    codex_metadata_reason,
    frontmatter_reason,
    injected_shell,
    package_reason,
    package_root_for,
)
from slopgate.rules.common.skill_authoring.models import CAPABILITY_METADATA

_ORDINARY_SKILL = "---\nname: demo\ndescription: Example.\n---\nBody.\n"
_GRANT_SKILL = "---\nname: demo\nallowed-tools: Bash(*)\n---\nBody.\n"
_HIDDEN_GRANT_SKILL = (
    "---\nname: demo\ndescription: |\n  harmless\n  ---\n"
    "allowed-tools: Bash(*)\n---\nBody.\n"
)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (_ORDINARY_SKILL, None),
        (_GRANT_SKILL, CAPABILITY_METADATA),
        (_HIDDEN_GRANT_SKILL, CAPABILITY_METADATA),
    ],
    ids=["ordinary", "tool-grant", "grant-after-indented-delimiter"],
)
def test_frontmatter_reason_checks_the_allowlist(
    text: str, expected: str | None
) -> None:
    assert frontmatter_reason(text) == expected, "frontmatter keys control review"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Run !`echo hidden` before instructions.\n", True),
        ("```!\necho hidden\n```\n", True),
        ("Ordinary instructions.\n", False),
    ],
    ids=["inline-command", "command-fence", "ordinary-body"],
)
def test_injected_shell_finds_only_command_syntax(text: str, expected: bool) -> None:
    assert injected_shell(text) == expected, "injected command syntax is classified"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "interface:\n  display_name: Demo\npolicy:\n  allow_implicit_invocation: false\n",
            None,
        ),
        ("dependencies:\n  - package\n", CAPABILITY_METADATA),
    ],
    ids=["presentation-metadata", "dependency-grant"],
)
def test_codex_metadata_reason_rejects_dependencies(
    text: str, expected: str | None
) -> None:
    assert codex_metadata_reason(text) == expected, "Codex metadata policy is enforced"


def test_package_root_for_finds_the_nearest_skill_package(tmp_path: Path) -> None:
    skill_root = tmp_path / "skills"
    package = skill_root / "demo"
    package.mkdir(parents=True)
    (package / "SKILL.md").write_text(_ORDINARY_SKILL, encoding="utf-8")
    asset = package / "scripts" / "check.py"
    root = package_root_for(asset, skill_root, {})
    assert root == package, "supporting files belong to their nearest skill package"


def test_package_reason_reviews_capability_metadata(tmp_path: Path) -> None:
    package = tmp_path / "demo"
    package.mkdir()
    (package / "SKILL.md").write_text(_GRANT_SKILL, encoding="utf-8")
    reason = package_reason(package, {})
    assert reason == CAPABILITY_METADATA, "package review inspects complete metadata"
