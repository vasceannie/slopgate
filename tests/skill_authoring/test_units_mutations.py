"""Direct behavior tests for native file mutation reconstruction."""

from __future__ import annotations

from collections.abc import Callable

from slopgate._types import ObjectDict
from slopgate.adapters.opencode_projection.models import OPERATION_UPDATE, ProjectedFile
from slopgate.constants import METADATA_CONTENT, TOOL_EDIT, TOOL_WRITE, WRITE_OPERATION
from slopgate.context import HookContext
from slopgate.rules.common.skill_authoring.mutations import reconstruct_mutations
from tests.skill_authoring.project import SkillProject

_ContextBuilder = Callable[[str, ObjectDict], HookContext]
_FILE_PATH_KEY = "file_path"
_SKILL = ".claude/skills/demo/SKILL.md"


def test_reconstruct_mutations_projects_a_write(
    skill_context: _ContextBuilder,
) -> None:
    context = skill_context(
        TOOL_WRITE,
        {_FILE_PATH_KEY: _SKILL, METADATA_CONTENT: "Draft body.\n"},
    )
    mutations = reconstruct_mutations(context)
    expected = (ProjectedFile(_SKILL, "Draft body.\n", WRITE_OPERATION, None),)
    assert mutations == expected, "Write content becomes a complete post-image"


def test_reconstruct_mutations_applies_a_unique_edit(
    skill_project: SkillProject,
    skill_context: _ContextBuilder,
) -> None:
    skill_project.put(_SKILL, "Before.\n")
    context = skill_context(
        TOOL_EDIT,
        {
            _FILE_PATH_KEY: _SKILL,
            "old_string": "Before.",
            "new_string": "After.",
        },
    )
    mutations = reconstruct_mutations(context)
    expected = (ProjectedFile(_SKILL, "After.\n", OPERATION_UPDATE, None),)
    assert mutations == expected, "Edit applies its unique preimage in order"
