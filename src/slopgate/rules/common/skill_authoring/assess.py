"""Assess complete skill mutations before protected-path exemptions."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Final

from slopgate.adapters.opencode_projection.models import OPERATION_DELETE
from slopgate.constants import ASK, WRITE_OPERATION
from slopgate.models import RuleFinding
from slopgate.util.logger import debug

from .metadata import package_reason, package_root_for
from .models import (
    EMPTY_ASSESSMENT,
    GLOBAL_SCOPE,
    PATH_ESCAPE,
    PLUGIN_ENTRYPOINT,
    PROJECT_SCOPE,
    PROTECTED_TARGET,
    SkillAuthoringAssessment,
    decision_for_reason,
    UNRESOLVED_MUTATION,
    skill_finding,
)
from .mutations import reconstruct_mutations
from .operations import (
    ClassifiedOperation,
    Operation,
    classify_operations,
    context_paths,
    native_operations,
    overlay_for,
    overlay_path,
    shell_operations,
    unknown_operations,
)
from .paths import (
    SkillPath,
    classify_path,
    exemption_spellings,
    deletion_spellings,
    exempt_candidates,
    spellings_allow_skill,
)
from .shell import plugin_entrypoint, plugin_scope

if TYPE_CHECKING:
    from slopgate.context import HookContext


_SKILL_MANAGER_TOOLS: Final = {
    "library-skills_save_skill": "save",
    "library-skills_delete_skill": OPERATION_DELETE,
}


@dataclass(slots=True)
class _AssessmentBuilder:
    ctx: HookContext
    findings: dict[tuple[str, str | None, str | None, str | None], RuleFinding] = field(
        default_factory=dict
    )
    exempt_paths: set[str] = field(default_factory=set)
    overlay: dict[Path, str | None] = field(default_factory=dict)


def _record(
    builder: _AssessmentBuilder,
    reason: str,
    state: SkillPath | None = None,
    scope: str | None = None,
) -> None:
    path_value = state.path if state is not None else None
    resolved = str(state.resolved) if state is not None and state.resolved else None
    actual_scope = scope or (state.scope if state is not None else None)
    key = (reason, path_value, resolved, actual_scope)
    builder.findings.setdefault(
        key,
        skill_finding(
            reason,
            path_value=path_value,
            resolved_path=resolved,
            scope=actual_scope,
        ),
    )
    _release_broad_patterns_for_review(builder, reason, state)


def _release_broad_patterns_for_review(
    builder: _AssessmentBuilder, reason: str, state: SkillPath | None
) -> None:
    """Let a review ask reach the host instead of being outranked by a broad deny.

    Hard denials (escape, policy) never release a pattern, and any more specific
    protected pattern that matches the path still denies.
    """
    if decision_for_reason(reason) != ASK or state is None:
        return
    if state.kind not in {PROJECT_SCOPE, "global"}:
        return
    spellings = exemption_spellings(state) | deletion_spellings(state)
    if spellings_allow_skill(
        spellings, builder.ctx.config.protected_paths, builder.ctx.cwd
    ):
        builder.exempt_paths.update(spellings)


def _path_reason(item: ClassifiedOperation) -> str | None:
    state = item.path
    if state.kind == "escape":
        return PATH_ESCAPE
    if state.kind == "unresolved":
        return UNRESOLVED_MUTATION
    if state.kind == "global":
        return GLOBAL_SCOPE
    if state.kind == PROJECT_SCOPE and state.root is None:
        return UNRESOLVED_MUTATION
    if (
        state.kind == PROJECT_SCOPE
        and item.operation.kind != OPERATION_DELETE
        and state.multiply_linked
    ):
        return UNRESOLVED_MUTATION
    return None


def _package_feature(
    builder: _AssessmentBuilder, item: ClassifiedOperation
) -> str | None:
    root = item.path.root
    if root is None:
        return UNRESOLVED_MUTATION
    package = package_root_for(overlay_path(item), root, builder.overlay)
    return package_reason(package, {}) or package_reason(package, builder.overlay)


def _record_operation(builder: _AssessmentBuilder, item: ClassifiedOperation) -> None:
    state = item.path
    reason = _path_reason(item)
    if reason is not None:
        _record(builder, reason, state)
        return
    if state.kind != PROJECT_SCOPE or state.root is None:
        return
    spellings = (
        deletion_spellings(state)
        if item.operation.kind == OPERATION_DELETE
        else exemption_spellings(state)
    )
    if not spellings_allow_skill(
        spellings, builder.ctx.config.protected_paths, builder.ctx.cwd
    ):
        # The protected-path rule only sees the spelling the tool used; a
        # symlink can reach a specifically protected target under another name.
        _record(builder, PROTECTED_TARGET, state)
        return
    if item.operation.uncertain:
        _record(builder, UNRESOLVED_MUTATION, state)
        return
    if item.operation.kind in {WRITE_OPERATION, "mkdir"} and state.multiply_linked:
        _record(builder, UNRESOLVED_MUTATION, state)
        return
    reason = _package_feature(builder, item)
    if reason is not None:
        _record(builder, reason, state)
        return
    builder.exempt_paths.update(spellings)


def _assess_operations(
    builder: _AssessmentBuilder, operations: list[Operation]
) -> None:
    classified = classify_operations(builder.ctx, operations)
    builder.overlay.update(overlay_for(classified))
    for item in classified:
        _record_operation(builder, item)


def _result(builder: _AssessmentBuilder) -> SkillAuthoringAssessment:
    if not builder.findings and not builder.exempt_paths:
        return EMPTY_ASSESSMENT
    known = frozenset(builder.exempt_paths)
    exempt = known | exempt_candidates(builder.ctx, known)
    return SkillAuthoringAssessment(exempt, tuple(builder.findings.values()))


def _unresolved_manager(builder: _AssessmentBuilder, paths: list[str]) -> None:
    state = classify_path(builder.ctx, paths[0]) if paths else None
    if state is not None:
        reason = _path_reason(
            ClassifiedOperation(Operation(state.path, WRITE_OPERATION), state)
        )
        if reason is not None:
            _record(builder, reason, state)
    _record(builder, UNRESOLVED_MUTATION, state)


def _dispatch_mutation(
    builder: _AssessmentBuilder,
    command: str,
    tool_kind: str | None,
) -> None:
    ctx = builder.ctx
    debug(
        "Assessing skill-authoring mutation",
        tool_name=ctx.tool_name,
        mutation_kind=tool_kind or ("shell" if command else "native"),
    )
    if tool_kind == OPERATION_DELETE:
        paths = context_paths(ctx)
        if paths:
            _assess_operations(
                builder, [Operation(path, OPERATION_DELETE) for path in paths]
            )
        else:
            _unresolved_manager(builder, paths)
        return
    if tool_kind == "save":
        files = reconstruct_mutations(ctx)
        if files is None:
            _unresolved_manager(builder, context_paths(ctx))
        else:
            _assess_operations(builder, native_operations(files))
        return
    if command:
        _assess_operations(builder, shell_operations(ctx, command))
        return
    files = reconstruct_mutations(ctx)
    if files is None:
        _assess_operations(builder, unknown_operations(context_paths(ctx)))
    else:
        _assess_operations(builder, native_operations(files))


def _assess(ctx: HookContext) -> SkillAuthoringAssessment:
    builder = _AssessmentBuilder(ctx)
    command = ctx.shell_command or ctx.bash_command
    tool_kind = _SKILL_MANAGER_TOOLS.get(ctx.tool_name.casefold())
    plugin = plugin_entrypoint(command)
    if plugin:
        _record(builder, PLUGIN_ENTRYPOINT, scope=plugin_scope(command))
    if not (ctx.mutating or tool_kind is not None or plugin):
        return _result(builder)
    _dispatch_mutation(builder, command, tool_kind)
    return _result(builder)


def _failed_assessment(error: Exception) -> SkillAuthoringAssessment:
    """Grant nothing and surface the defect as a blocking review finding."""
    finding = skill_finding(UNRESOLVED_MUTATION)
    finding.metadata["assessment_error"] = repr(error)
    return SkillAuthoringAssessment(frozenset(), (finding,))


def assess_skill_authoring(ctx: HookContext) -> SkillAuthoringAssessment:
    """Return path exemptions and review findings for one normalized tool call.

    Any defect while assessing fails closed: no exemptions are granted, so the
    caller's baseline protected-path checks still apply in full.
    """
    if not ctx.config.skill_authoring_enabled:
        return EMPTY_ASSESSMENT
    try:
        return _assess(ctx)
    except Exception as error:
        return _failed_assessment(error)
