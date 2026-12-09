"""Bounded properties for skill metadata projections."""

from __future__ import annotations

from hypothesis import given, settings, strategies

from slopgate.constants import ASK
from slopgate.rules.common.skill_authoring.metadata import (
    codex_metadata_reason,
    frontmatter_reason,
    package_reason,
    package_root_for,
)
from slopgate.rules.common.skill_authoring.models import (
    CAPABILITY_METADATA,
    GLOBAL_SKILL_SCOPE,
    METADATA_PATH,
    PROJECT_SCOPE,
    RESOLVED_PATH_KEY,
    RULE_ID,
    SKILL_REASON_KEY,
    SKILL_SCOPE_KEY,
    skill_finding,
)
from tests.skill_authoring.project import temporary_skill_project

_TEXT = strategies.text(alphabet="abcdefghijklmnopqrstuvwxyz", max_size=16)
_NAME = strategies.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=8)


@settings(max_examples=16)
@given(name=_NAME, description=_TEXT)
def test_frontmatter_reason_accepts_allowlisted_generated_metadata(
    name: str, description: str
) -> None:
    text = f"---\nname: {name}\ndescription: {description}\n---\n"
    reason = frontmatter_reason(text)
    assert reason is None, "generated ordinary frontmatter remains non-elevated"


@settings(max_examples=16)
@given(label=_TEXT)
def test_codex_metadata_reason_accepts_generated_presentation_text(label: str) -> None:
    text = f"interface:\n  display_name: {label}\n"
    reason = codex_metadata_reason(text)
    assert reason is None, "presentation-only Codex metadata remains ordinary"


@settings(max_examples=16)
@given(package_name=_NAME, asset_name=_NAME)
def test_package_root_for_stays_with_the_containing_skill(
    package_name: str, asset_name: str
) -> None:
    with temporary_skill_project() as project:
        package = project.root / package_name
        package.mkdir()
        (package / "SKILL.md").write_text("Body.\n", encoding="utf-8")
        asset = package / "scripts" / f"{asset_name}.py"
        root = package_root_for(asset, project.root, {})
    assert root == package, "supporting-file paths map to their skill directory"


@settings(max_examples=16)
@given(body=_TEXT)
def test_package_reason_accepts_ordinary_generated_body(body: str) -> None:
    with temporary_skill_project() as project:
        package = project.root / "demo"
        package.mkdir()
        (package / "SKILL.md").write_text(f"Instructions: {body}\n", encoding="utf-8")
        reason = package_reason(package, {})
    assert reason is None, "ordinary package content requires no review"


@settings(max_examples=16)
@given(
    path=_NAME,
    resolved=_NAME,
    scope=strategies.sampled_from((PROJECT_SCOPE, GLOBAL_SKILL_SCOPE)),
)
def test_skill_finding_preserves_generated_known_path_metadata(
    path: str, resolved: str, scope: str
) -> None:
    finding = skill_finding(
        CAPABILITY_METADATA,
        path_value=path,
        resolved_path=resolved,
        scope=scope,
    )
    expected = {
        SKILL_REASON_KEY: CAPABILITY_METADATA,
        METADATA_PATH: path,
        RESOLVED_PATH_KEY: resolved,
        SKILL_SCOPE_KEY: scope,
    }
    assert finding.rule_id == RULE_ID, "skill findings use the stable rule identity"
    assert finding.metadata == expected, "known location metadata is preserved exactly"
    assert finding.decision == ASK, "capability metadata remains authorization-gated"
