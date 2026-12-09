"""Bounded properties for ordinary skill writes and assessment outcomes."""

from __future__ import annotations

from hypothesis import given, settings, strategies

from slopgate.adapters.opencode_projection.models import ProjectedFile
from slopgate.constants import (
    METADATA_CONTENT,
    METADATA_PATH,
    TOOL_WRITE,
    WRITE_OPERATION,
)
from slopgate.context import build_context
from slopgate.rules.common.skill_authoring.assess import assess_skill_authoring
from slopgate.rules.common.skill_authoring.mutations import reconstruct_mutations
from tests.skill_authoring.project import temporary_skill_project

_SKILL = ".claude/skills/demo/SKILL.md"
_CONTENT = strategies.text(alphabet="abcdefghijklmnopqrstuvwxyz .", max_size=24)


@settings(max_examples=12)
@given(content=_CONTENT)
def test_reconstruct_mutations_preserves_generated_write_content(content: str) -> None:
    with temporary_skill_project() as project:
        context = build_context(
            project.payload(
                TOOL_WRITE,
                {METADATA_PATH: _SKILL, METADATA_CONTENT: content},
            )
        )
        projected = reconstruct_mutations(context)
    expected = (ProjectedFile(_SKILL, content, WRITE_OPERATION, None),)
    assert projected == expected, "generated Write content remains an exact post-image"


@settings(max_examples=12)
@given(content=_CONTENT)
def test_assess_skill_authoring_exempts_ordinary_generated_content(
    content: str,
) -> None:
    with temporary_skill_project() as project:
        context = build_context(
            project.payload(
                TOOL_WRITE,
                {METADATA_PATH: _SKILL, METADATA_CONTENT: content},
            )
        )
        assessment = assess_skill_authoring(context)
    assert assessment.findings == (), "ordinary generated skill content needs no review"
    assert _SKILL in assessment.exempt_paths, (
        "ordinary project paths retain their exemption"
    )
